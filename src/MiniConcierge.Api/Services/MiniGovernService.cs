using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;

namespace MiniConcierge.Api.Services;

/// <summary>
/// miniGovern in the API (R4): the authority service. Submit request →
/// approve/deny (dual-approval enforcement) → issue grant (only on a
/// preceding C1 ALLOW — the evaluation record is stored as the grant's
/// <c>authorizationEvidence</c>) → revoke (bumps <c>consentVersion</c>, writes
/// the revocation ledger entry, makes the grant fail C1/C3 revalidation on
/// the next call) → revalidate (expiry, revocation, policy version, spec
/// binding, dual approval).
///
/// Every authority transition writes its outbox row in the SAME transaction
/// as the state change (§5.2 atomic-write rule). The relay is deferred —
/// rows accumulate unpublished (see <see cref="OutboxRow"/>).
/// </summary>
public sealed class MiniGovernService
{
    public const string BaselinePolicyId = "sec-baseline-c0c4-ratified";
    public const string ApproverRole = "approver";

    private readonly AppDbContext _db;
    private readonly GrantSigningService _signing;
    private readonly IAuthorizationEvaluator _evaluator;
    private readonly int _sessionLifetimeHours;
    private readonly int _grantLifetimeHours;

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    public MiniGovernService(
        AppDbContext db,
        GrantSigningService signing,
        IAuthorizationEvaluator evaluator,
        IConfiguration configuration)
    {
        _db = db;
        _signing = signing;
        _evaluator = evaluator;
        _sessionLifetimeHours = configuration.GetValue("Authority:SessionLifetimeHours", 8);
        _grantLifetimeHours = configuration.GetValue("Authority:GrantLifetimeHours", 24);
    }

    public GrantSigningService Signing => _signing;

    // ---- Sessions (O7: opaque server-side sessions) ----

    /// <summary>
    /// Creates a principal + session. The returned token is shown once; only
    /// its SHA-256 hash is stored. Roles are assigned by the authority here —
    /// no other endpoint accepts a role parameter (R4-AC4).
    /// </summary>
    public async Task<(Principal Principal, string Token)> CreateSessionAsync(
        string displayName,
        string tenantId,
        List<string> roles,
        string authMethod,
        CancellationToken cancellationToken)
    {
        var tokenBytes = RandomNumberGenerator.GetBytes(32);
        var token = "sess_" + Convert.ToBase64String(tokenBytes)
            .Replace('+', '-').Replace('/', '_').TrimEnd('=');
        var now = TruncateToMicroseconds(DateTime.UtcNow);
        var principal = new Principal
        {
            Id = Guid.NewGuid(),
            DisplayName = displayName,
            TenantId = tenantId,
            Roles = roles.ToArray(),
            AuthMethod = authMethod,
            SessionTokenHash = Sha256Hex(token),
            AuthenticatedAtUtc = now,
            SessionExpiresAtUtc = now.AddHours(_sessionLifetimeHours),
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
        };
        _db.Principals.Add(principal);
        await _db.SaveChangesAsync(cancellationToken);
        return (principal, token);
    }

    /// <summary>Resolves an opaque session token to its principal, if valid and unexpired.</summary>
    public async Task<Principal?> ResolveSessionAsync(string token, CancellationToken cancellationToken)
    {
        var hash = Sha256Hex(token);
        var principal = await _db.Principals
            .FirstOrDefaultAsync(p => p.SessionTokenHash == hash, cancellationToken);
        if (principal is null || DateTime.UtcNow > principal.SessionExpiresAtUtc)
        {
            return null;
        }

        return principal;
    }

    /// <summary>Revokes a session: it authorizes nothing from this call on.</summary>
    public async Task<bool> RevokeSessionAsync(Guid principalId, CancellationToken cancellationToken)
    {
        var principal = await _db.Principals.FindAsync([principalId], cancellationToken);
        if (principal is null)
        {
            return false;
        }

        principal.SessionExpiresAtUtc = TruncateToMicroseconds(DateTime.UtcNow).AddSeconds(-1);
        principal.UpdatedAtUtc = TruncateToMicroseconds(DateTime.UtcNow);
        await _db.SaveChangesAsync(cancellationToken);
        return true;
    }

    // ---- Policy ----

    /// <summary>
    /// Returns the active policy, ensuring the baseline policy exists when
    /// the table is empty. The baseline policy is system configuration, not
    /// seed data: no principals, requests, or grants are ever seeded.
    /// </summary>
    public async Task<Policy> GetActivePolicyAsync(CancellationToken cancellationToken)
    {
        var policy = await _db.Policies
            .Where(p => p.IsActive)
            .OrderByDescending(p => p.Version)
            .FirstOrDefaultAsync(cancellationToken);
        if (policy is not null)
        {
            return policy;
        }

        var now = TruncateToMicroseconds(DateTime.UtcNow);
        policy = new Policy
        {
            Id = Guid.NewGuid(),
            PolicyId = BaselinePolicyId,
            Version = 1,
            // The scope defines the baseline hash as the constant SHA-256 of
            // the literal string 'policy:sec-baseline-c0c4-ratified'.
            PolicyHash = CanonicalJson.Sha256Hex("policy:sec-baseline-c0c4-ratified"),
            EvaluatorVersionsJson = JsonSerializer.Serialize(
                new Dictionary<string, string>
                {
                    ["C0"] = AuthorizationEvaluator.SeamVersion,
                    ["C1"] = AuthorizationEvaluator.SeamVersion,
                    ["C2"] = AuthorizationEvaluator.SeamVersion,
                    ["C3"] = AuthorizationEvaluator.SeamVersion,
                    ["C4"] = AuthorizationEvaluator.SeamVersion,
                }, JsonOptions),
            ForbiddenCapabilitiesJson = JsonSerializer.Serialize(
                new List<string> { "mission.delete", "system.admin" }, JsonOptions),
            TransactEnabled = false,
            IsActive = true,
            CreatedAtUtc = now,
        };
        _db.Policies.Add(policy);
        await _db.SaveChangesAsync(cancellationToken);
        return policy;
    }

    // ---- Requests ----

    public async Task<(AuthorizationRequest? Request, string? Error)> CreateRequestAsync(
        Principal requester,
        Guid missionId,
        List<string> capabilities,
        string sideEffectClass,
        List<string> targetResources,
        string riskLevel,
        bool dualApprovalRequired,
        DateTime validUntilUtc,
        CancellationToken cancellationToken)
    {
        if (sideEffectClass is not ("READ_ONLY" or "WRITE" or "TRANSACT"))
        {
            return (null, "sideEffectClass must be READ_ONLY, WRITE, or TRANSACT.");
        }

        if (riskLevel is not ("LOW" or "MEDIUM" or "HIGH"))
        {
            return (null, "riskLevel must be LOW, MEDIUM, or HIGH.");
        }

        if (capabilities.Count == 0)
        {
            return (null, "at least one capability is required.");
        }

        if (targetResources.Count == 0)
        {
            return (null, "at least one target resource is required.");
        }

        var mission = await _db.Missions.FindAsync([missionId], cancellationToken);
        if (mission is null)
        {
            return (null, "mission-not-found");
        }

        if (mission.TenantId is not null && mission.TenantId != requester.TenantId)
        {
            return (null, "mission-tenant-mismatch");
        }

        var policy = await GetActivePolicyAsync(cancellationToken);
        var now = TruncateToMicroseconds(DateTime.UtcNow);
        var request = new AuthorizationRequest
        {
            Id = Guid.NewGuid(),
            MissionId = missionId,
            PrincipalId = requester.Id,
            CapabilitiesJson = JsonSerializer.Serialize(capabilities, JsonOptions),
            SideEffectClass = sideEffectClass,
            TargetResourcesJson = JsonSerializer.Serialize(targetResources, JsonOptions),
            RiskLevel = riskLevel,
            Status = "PENDING",
            RequestedAtUtc = now,
            DecidedAtUtc = null,
            DecidedBy = null,
            Rationale = null,
            ValidUntilUtc = validUntilUtc,
            ConsentVersion = 1,
            AuthorizationGrantId = null,
            PolicyId = policy.PolicyId,
            PolicyVersion = policy.Version,
            DualApprovalRequired = dualApprovalRequired,
            ApprovalsJson = JsonSerializer.Serialize(new List<Approval>(), JsonOptions),
            SpecHash = mission.ComputeSpecHash(),
            SpecVersion = mission.SpecVersion,
        };

        _db.AuthorizationRequests.Add(request);
        AppendOutbox(
            "AUTHORIZATION_REQUESTED",
            request.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["requestId"] = request.Id.ToString(),
                ["missionId"] = missionId.ToString(),
                ["principalId"] = requester.Id.ToString(),
                ["sideEffectClass"] = sideEffectClass,
                ["status"] = "PENDING",
            }),
            correlationId: request.Id,
            causationId: null);
        await _db.SaveChangesAsync(cancellationToken);
        return (request, null);
    }

    public async Task<(AuthorizationRequest? Request, string? Error)> ApproveRequestAsync(
        Guid requestId,
        Principal approver,
        CancellationToken cancellationToken)
    {
        var request = await _db.AuthorizationRequests.FindAsync([requestId], cancellationToken);
        if (request is null)
        {
            return (null, "request-not-found");
        }

        if (request.Status != "PENDING")
        {
            return (null, "request-not-pending");
        }

        if (DateTime.UtcNow > request.ValidUntilUtc)
        {
            return (null, "request-expired");
        }

        if (!approver.Roles.Contains(ApproverRole))
        {
            return (null, "not-approver");
        }

        if (approver.Id == request.PrincipalId)
        {
            return (null, "self-approval-forbidden");
        }

        var approvals = request.Approvals;
        if (approvals.Any(a => a.ApproverPrincipalId == approver.Id))
        {
            return (null, "already-approved");
        }

        var now = TruncateToMicroseconds(DateTime.UtcNow);
        approvals.Add(new Approval(approver.Id, now));
        request.ApprovalsJson = JsonSerializer.Serialize(approvals, JsonOptions);

        var distinctApprovers = approvals.Select(a => a.ApproverPrincipalId).Distinct().Count();
        var satisfied = request.DualApprovalRequired ? distinctApprovers >= 2 : distinctApprovers >= 1;
        if (satisfied)
        {
            request.Status = "APPROVED";
            request.DecidedAtUtc = now;
            request.DecidedBy = approver.Id;
        }

        await _db.SaveChangesAsync(cancellationToken);
        return (request, null);
    }

    public async Task<(AuthorizationRequest? Request, string? Error)> DenyRequestAsync(
        Guid requestId,
        Principal approver,
        string reason,
        CancellationToken cancellationToken)
    {
        var request = await _db.AuthorizationRequests.FindAsync([requestId], cancellationToken);
        if (request is null)
        {
            return (null, "request-not-found");
        }

        if (request.Status != "PENDING")
        {
            return (null, "request-not-pending");
        }

        if (!approver.Roles.Contains(ApproverRole))
        {
            return (null, "not-approver");
        }

        var now = TruncateToMicroseconds(DateTime.UtcNow);
        request.Status = "DENIED";
        request.DecidedAtUtc = now;
        request.DecidedBy = approver.Id;
        request.Rationale = reason;

        AppendOutbox(
            "AUTHORIZATION_DENIED",
            request.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["requestId"] = request.Id.ToString(),
                ["decidedBy"] = approver.Id.ToString(),
                ["reason"] = reason,
                ["status"] = "DENIED",
            }),
            correlationId: request.Id,
            causationId: null);
        await _db.SaveChangesAsync(cancellationToken);
        return (request, null);
    }

    // ---- Grants ----

    public async Task<(AuthorizationGrant? Grant, string? Error)> IssueGrantAsync(
        Guid requestId,
        Principal issuer,
        CancellationToken cancellationToken)
    {
        var request = await _db.AuthorizationRequests.FindAsync([requestId], cancellationToken);
        if (request is null)
        {
            return (null, "request-not-found");
        }

        if (request.Status != "APPROVED")
        {
            return (null, "request-not-approved");
        }

        if (DateTime.UtcNow > request.ValidUntilUtc)
        {
            return (null, "request-expired");
        }

        if (!issuer.Roles.Contains(ApproverRole))
        {
            return (null, "not-approver");
        }

        var mission = await _db.Missions.FindAsync([request.MissionId], cancellationToken);
        if (mission is null)
        {
            return (null, "mission-not-found");
        }

        var requester = await _db.Principals.FindAsync([request.PrincipalId], cancellationToken);
        if (requester is null)
        {
            return (null, "requester-not-found");
        }

        var policy = await GetActivePolicyAsync(cancellationToken);
        var now = TruncateToMicroseconds(DateTime.UtcNow);

        // Candidate grant (unsigned, evidence pending): the C1 evaluation of
        // this candidate produces the evidence that is then bound into it.
        var grant = new AuthorizationGrant
        {
            Id = Guid.NewGuid(),
            RequestId = request.Id,
            MissionId = request.MissionId,
            GrantedTo = request.PrincipalId,
            IssuedBy = issuer.Id,
            Issuer = GrantSigningService.Issuer,
            KeyId = _signing.KeyId,
            Signature = string.Empty,
            IssuedAtUtc = now,
            ExpiresAtUtc = now.AddHours(_grantLifetimeHours),
            CapabilitiesJson = request.CapabilitiesJson,
            PermittedSideEffect = request.SideEffectClass,
            ConsentVersion = 1,
            IsRevoked = false,
            RevocationReason = null,
            RevokedAtUtc = null,
            PolicyId = policy.PolicyId,
            PolicyVersion = policy.Version,
            TargetResourcesJson = request.TargetResourcesJson,
            SpecHash = mission.ComputeSpecHash(),
            SpecVersion = mission.SpecVersion,
            AuthorizationEvidenceJson = string.Empty,
            DualApprovalJson = JsonSerializer.Serialize(
                new DualApproval(request.DualApprovalRequired, request.Approvals), JsonOptions),
        };

        var evaluation = _evaluator.EvaluateC1(request, grant, policy, requester, forIssuance: true);
        if (!evaluation.Allowed)
        {
            return (null, $"c1-deny:{evaluation.ReasonCode}");
        }

        grant.AuthorizationEvidenceJson = JsonSerializer.Serialize(
            new AuthorizationEvidence(
                evaluation.EvaluationId,
                evaluation.EvaluatorVersion,
                evaluation.InputsDigest,
                evaluation.ReasonCode,
                evaluation.DecidedAtUtc),
            JsonOptions);
        grant.Signature = _signing.Sign(GrantSigningService.CanonicalGrantBody(grant));

        request.AuthorizationGrantId = grant.Id;
        _db.AuthorizationGrants.Add(grant);
        AppendOutbox(
            "AUTHORIZATION_GRANTED",
            grant.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["grantId"] = grant.Id.ToString(),
                ["requestId"] = request.Id.ToString(),
                ["grantedTo"] = grant.GrantedTo.ToString(),
                ["issuedBy"] = issuer.Id.ToString(),
                ["status"] = "ACTIVE",
            }),
            correlationId: request.Id,
            causationId: grant.Id);
        await _db.SaveChangesAsync(cancellationToken);
        return (grant, null);
    }

    public async Task<(AuthorizationGrant? Grant, string? Error)> RevokeGrantAsync(
        Guid grantId,
        Principal revoker,
        string reason,
        CancellationToken cancellationToken)
    {
        var grant = await _db.AuthorizationGrants.FindAsync([grantId], cancellationToken);
        if (grant is null)
        {
            return (null, "grant-not-found");
        }

        if (!revoker.Roles.Contains(ApproverRole))
        {
            return (null, "not-approver");
        }

        if (grant.IsRevoked)
        {
            return (null, "grant-already-revoked");
        }

        var now = TruncateToMicroseconds(DateTime.UtcNow);
        grant.IsRevoked = true;
        grant.RevocationReason = reason;
        grant.RevokedAtUtc = now;
        // Bumps consentVersion so any cached copy is stale (R4-AC9).
        grant.ConsentVersion += 1;

        // Revocation ledger entry (hash-chained, append-only) + outbox row,
        // in the SAME transaction as the revocation (R4-AC9).
        var payload = CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["grantId"] = grant.Id.ToString(),
            ["revokedBy"] = revoker.Id.ToString(),
            ["reason"] = reason,
            ["revokedAt"] = CanonicalJson.FormatTimestamp(now),
            ["consentVersion"] = grant.ConsentVersion,
        });
        await AppendLedgerEntryAsync("AUTHORIZATION_REVOKED", grant.Id.ToString(), payload, cancellationToken);
        AppendOutbox(
            "AUTHORIZATION_REVOKED",
            grant.Id.ToString(),
            payload,
            correlationId: grant.RequestId,
            causationId: grant.Id);
        await _db.SaveChangesAsync(cancellationToken);
        return (grant, null);
    }

    // ---- Revalidation / derived status ----

    /// <summary>
    /// The dispatch gate contract (R4 defines it, R5 builds dispatch):
    /// revalidate a grant server-side at the moment of the call — C1 via the
    /// seam plus the C3 boundary check against the mission's current spec.
    /// </summary>
    public async Task<(EvaluationRecord Evaluation, bool C3Pass)?> RevalidateGrantAsync(
        Guid grantId,
        Guid missionId,
        Principal principal,
        CancellationToken cancellationToken)
    {
        var grant = await _db.AuthorizationGrants.FindAsync([grantId], cancellationToken);
        if (grant is null)
        {
            return null;
        }

        var mission = await _db.Missions.FindAsync([missionId], cancellationToken);
        if (mission is null)
        {
            return null;
        }

        var request = await _db.AuthorizationRequests.FindAsync([grant.RequestId], cancellationToken);
        if (request is null)
        {
            return null;
        }

        var policy = await GetActivePolicyAsync(cancellationToken);
        var evaluation = _evaluator.EvaluateC1(request, grant, policy, principal);
        var c3 = _evaluator.CheckC3(grant, mission, await LedgerReachableAsync(grant.Id, cancellationToken));
        return (evaluation, c3);
    }

    /// <summary>
    /// Derived grant status, computed at read time: REVOKED &gt; EXPIRED &gt;
    /// SUPERSEDED (spec binding or policy version moved) &gt; ACTIVE.
    /// </summary>
    public async Task<string> ComputeGrantStatusAsync(AuthorizationGrant grant, CancellationToken cancellationToken)
    {
        if (grant.IsRevoked)
        {
            return "REVOKED";
        }

        if (DateTime.UtcNow > grant.ExpiresAtUtc)
        {
            return "EXPIRED";
        }

        var policy = await GetActivePolicyAsync(cancellationToken);
        if (grant.PolicyId != policy.PolicyId || grant.PolicyVersion != policy.Version)
        {
            return "SUPERSEDED";
        }

        var mission = await _db.Missions.FindAsync([grant.MissionId], cancellationToken);
        if (mission is not null
            && (grant.SpecHash != mission.ComputeSpecHash() || grant.SpecVersion != mission.SpecVersion))
        {
            return "SUPERSEDED";
        }

        return "ACTIVE";
    }

    /// <summary>
    /// Ledger reachability for the C3 check: the grant's issuance is durably
    /// recorded iff its AUTHORIZATION_GRANTED outbox row exists.
    /// </summary>
    public async Task<bool> LedgerReachableAsync(Guid grantId, CancellationToken cancellationToken) =>
        await _db.OutboxRows.AnyAsync(
            o => o.AggregateId == grantId.ToString() && o.EventType == "AUTHORIZATION_GRANTED",
            cancellationToken);

    // ---- Internals ----

    private void AppendOutbox(
        string eventType,
        string aggregateId,
        string canonicalPayload,
        Guid? correlationId,
        Guid? causationId)
    {
        _db.OutboxRows.Add(new OutboxRow
        {
            Id = Guid.NewGuid(),
            EventType = eventType,
            AggregateId = aggregateId,
            Payload = canonicalPayload,
            CorrelationId = correlationId,
            CausationId = causationId,
            CreatedAtUtc = TruncateToMicroseconds(DateTime.UtcNow),
            PublishedAtUtc = null,
        });
    }

    private async Task AppendLedgerEntryAsync(
        string entryType,
        string aggregateId,
        string canonicalPayload,
        CancellationToken cancellationToken)
    {
        var last = await _db.LedgerEntries
            .OrderByDescending(e => e.Sequence)
            .FirstOrDefaultAsync(cancellationToken);
        var previousHash = last?.Hash ?? new string('0', 64);
        var hash = CanonicalJson.Sha256Hex(previousHash + canonicalPayload);
        _db.LedgerEntries.Add(new LedgerEntry
        {
            Id = Guid.NewGuid(),
            EntryType = entryType,
            AggregateId = aggregateId,
            CanonicalPayload = canonicalPayload,
            PreviousHash = previousHash,
            Hash = hash,
            CreatedAtUtc = TruncateToMicroseconds(DateTime.UtcNow),
        });
    }

    private static string Sha256Hex(string text) => CanonicalJson.Sha256Hex(text);

    private static DateTime TruncateToMicroseconds(DateTime value)
        => new(value.Ticks - (value.Ticks % 10), DateTimeKind.Utc);
}
