using MiniConcierge.Api.Models;

namespace MiniConcierge.Api.Services;

/// <summary>
/// The C1/C3 enforcement seam (R4 — the boundary the evaluator port plugs
/// into). THE SEAM, NOT THE PORT: this is the authority's minimal
/// issuance-check implementation, sufficient for R4's acceptance test. The
/// port slice (E1, separate) rewrites C0–C4 in C# and replaces this
/// implementation's internals behind this frozen interface; it must adopt
/// this interface and the grant↔receipt mapping by reference.
/// </summary>
public interface IAuthorizationEvaluator
{
    /// <summary>
    /// C1 evaluation. <paramref name="grant"/> is null when no grant is
    /// presented (runtime) — WRITE/TRANSACT then DENY (grant-required);
    /// READ_ONLY may ALLOW on roles + policy. At issuance the caller passes
    /// the candidate (unsigned) grant with <paramref name="forIssuance"/>
    /// true; the evidence and signature checks are skipped there because the
    /// evaluation record this call produces BECOMES the grant's evidence and
    /// the signature is computed after it — that is the only path on which
    /// an unsigned, evidence-less grant is evaluated. At runtime
    /// (<paramref name="forIssuance"/> false) a grant without evidence or
    /// with a bad signature is denied (R4-AC8, R4-AC5).
    /// <paramref name="principal"/> is the principal the grant is exercised
    /// by (the requester at issuance, the caller at runtime).
    /// </summary>
    EvaluationRecord EvaluateC1(
        AuthorizationRequest request,
        AuthorizationGrant? grant,
        Policy policy,
        Principal principal,
        bool forIssuance = false);

    /// <summary>
    /// C3 boundary check: the grant's spec binding against the mission's
    /// CURRENT spec, plus revocation/expiry and ledger reachability
    /// (the caller proves the grant's issuance is durably recorded).
    /// </summary>
    bool CheckC3(AuthorizationGrant grant, Mission mission, bool ledgerReachable);
}

/// <summary>
/// C1 evaluation record: ALLOW/DENY + reason code. The ALLOW record of an
/// issuance evaluation is stored on the grant as its
/// <see cref="AuthorizationEvidence"/> (R4-AC8).
/// </summary>
public sealed record EvaluationRecord(
    Guid EvaluationId,
    string EvaluatorVersion,
    string InputsDigest,
    string ReasonCode,
    DateTime DecidedAtUtc,
    string Outcome)
{
    public bool Allowed => Outcome == "ALLOW";
}

/// <summary>
/// Minimal rules implementation behind the seam (R4). Sufficient for R4's
/// acceptance test: grant-required for WRITE/TRANSACT, expiry, revocation,
/// policy version, spec binding (via <see cref="IAuthorizationEvaluator.CheckC3"/>),
/// dual approval, forbidden capabilities, transactEnabled default false.
/// Labeled in code and README as the authority's issuance-check
/// implementation — NOT the ported evaluator.
/// </summary>
public sealed class AuthorizationEvaluator : IAuthorizationEvaluator
{
    /// <summary>Seam implementation version, recorded as data (policy.evaluatorVersions).</summary>
    public const string SeamVersion = "r4-seam-1";

    private readonly GrantSigningService _signing;

    public AuthorizationEvaluator(GrantSigningService signing)
    {
        _signing = signing;
    }

    public EvaluationRecord EvaluateC1(
        AuthorizationRequest request,
        AuthorizationGrant? grant,
        Policy policy,
        Principal principal,
        bool forIssuance = false)
    {
        var inputsDigest = ComputeInputsDigest(request, grant, policy, principal);
        var now = TruncateToMicroseconds(DateTime.UtcNow);

        EvaluationRecord Deny(string reason) => new(
            Guid.NewGuid(), SeamVersion, inputsDigest, reason, now, "DENY");
        EvaluationRecord Allow(string reason) => new(
            Guid.NewGuid(), SeamVersion, inputsDigest, reason, now, "ALLOW");

        // Forbidden capabilities are data, not code — deny regardless of grant.
        if (request.Capabilities.Any(c => policy.ForbiddenCapabilities.Contains(c)))
        {
            return Deny("forbidden-capability");
        }

        if (grant is null)
        {
            // Roles alone never ALLOW a WRITE or TRANSACT (§3.4).
            return request.SideEffectClass switch
            {
                "READ_ONLY" => Allow("read-only-roles"),
                "WRITE" or "TRANSACT" => Deny("grant-required"),
                _ => Deny("unknown-side-effect-class"),
            };
        }

        // A grant WITHOUT a linked C1 ALLOW evaluation is invalid by
        // construction (R4-AC8) — it cannot be issued, and a hand-built one
        // fails verification here. At issuance (forIssuance) the evidence
        // does not exist yet: this evaluation's record BECOMES the evidence,
        // so the check is skipped on that path only.
        if (!forIssuance && grant.AuthorizationEvidence is null)
        {
            return Deny("missing-evidence");
        }

        // A forged grant (bad signature) is rejected (R4-AC5). At issuance
        // the candidate is unsigned; the signature is computed after this
        // evaluation, so the check is skipped on that path only.
        if (!forIssuance && !_signing.VerifyGrant(grant))
        {
            return Deny("bad-signature");
        }

        if (grant.IsRevoked)
        {
            return Deny("grant-revoked");
        }

        if (now > grant.ExpiresAtUtc)
        {
            return Deny("grant-expired");
        }

        if (grant.PolicyId != policy.PolicyId || grant.PolicyVersion != policy.Version)
        {
            return Deny("policy-version-mismatch");
        }

        if (grant.MissionId != request.MissionId)
        {
            return Deny("mission-mismatch");
        }

        if (grant.RequestId != request.Id)
        {
            return Deny("request-mismatch");
        }

        if (grant.GrantedTo != principal.Id)
        {
            return Deny("not-grantee");
        }

        if (grant.PermittedSideEffect != request.SideEffectClass)
        {
            return Deny("side-effect-mismatch");
        }

        if (grant.DualApproval is { Required: true } dual)
        {
            var distinctApprovers = dual.Approvals
                .Select(a => a.ApproverPrincipalId)
                .Distinct()
                .ToList();
            if (distinctApprovers.Count < 2
                || distinctApprovers.Contains(request.PrincipalId))
            {
                return Deny("dual-approval-unsatisfied");
            }
        }

        if (request.SideEffectClass == "TRANSACT" && !policy.TransactEnabled)
        {
            return Deny("transact-disabled");
        }

        if (!request.Capabilities.All(c => grant.Capabilities.Contains(c)))
        {
            return Deny("capability-not-granted");
        }

        // A grant without target resources authorizes nothing.
        if (grant.TargetResources.Count == 0
            || !request.TargetResources.All(r => grant.TargetResources.Contains(r)))
        {
            return Deny("resource-not-granted");
        }

        return Allow("grant-valid");
    }

    public bool CheckC3(AuthorizationGrant grant, Mission mission, bool ledgerReachable)
    {
        if (!ledgerReachable)
        {
            return false;
        }

        if (grant.MissionId != mission.Id)
        {
            return false;
        }

        // Spec change voids the grant (R4-AC7/AC10): the grant's specHash is
        // compared against the mission's CURRENT spec hash.
        if (grant.SpecHash != mission.ComputeSpecHash()
            || grant.SpecVersion != mission.SpecVersion)
        {
            return false;
        }

        if (grant.IsRevoked)
        {
            return false;
        }

        if (DateTime.UtcNow > grant.ExpiresAtUtc)
        {
            return false;
        }

        return true;
    }

    private static string ComputeInputsDigest(
        AuthorizationRequest request,
        AuthorizationGrant? grant,
        Policy policy,
        Principal principal)
    {
        var canonical = CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["requestId"] = request.Id.ToString(),
            ["capabilities"] = request.Capabilities,
            ["sideEffectClass"] = request.SideEffectClass,
            ["targetResources"] = request.TargetResources,
            ["grantId"] = grant?.Id.ToString(),
            ["policyId"] = policy.PolicyId,
            ["policyVersion"] = policy.Version,
            ["principalId"] = principal.Id.ToString(),
        });
        return CanonicalJson.Sha256Hex(canonical);
    }

    private static DateTime TruncateToMicroseconds(DateTime value)
        => new(value.Ticks - (value.Ticks % 10), DateTimeKind.Utc);
}
