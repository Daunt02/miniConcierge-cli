using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;

namespace MiniConcierge.Api.Services;

/// <summary>
/// The C4 evaluation result: the gate decision the completion path acts
/// on. ALLOW only when the capsule exists, the verification path returns
/// VERIFIED, and the capsule's Merkle root matches the recomputed root.
/// </summary>
public sealed record C4Evaluation(
    string Outcome,
    string ReasonCode,
    string EvaluationId,
    Guid? CapsuleId,
    string InputsDigest,
    string? EvidenceDigest,
    List<VerificationDiagnostic> Diagnostics);

/// <summary>
/// R6 C4 check — the evidence-verification implementation, NOT the ported
/// evaluator (the port adopts the frozen <see cref="IEvidenceVerifier"/>
/// interface and replaces these internals; R6's callers do not change).
/// The completion path calls this; the gate decision is made server-side
/// at the transition — a client may request a seal or a verification via
/// the endpoints, but the gate decision is never a client-supplied value.
/// Check structure (the TS <c>evaluateC4</c> check structure, with real
/// verification substituted for the asserted parts): (a) mandatory
/// evidence digests present (intake receipt, DAG spec, execution log,
/// gate decisions — real presence checks against stored rows, not flag
/// checks); (b) seal the capsule; (c) call the verification path on the
/// sealed capsule. No <c>tamperSimulation</c> input, no hardcoded
/// verification report, no literal <c>signatureVerified: true</c>.
/// </summary>
public sealed class C4EvaluationService
{
    /// <summary>R6's own evaluator version (recorded — not the TS 'c4-seal-merkle-ed25519-v2.8').</summary>
    public const string EvaluatorVersion = "miniEvidence-c4-v1";

    private readonly AppDbContext _db;
    private readonly CapsuleService _capsules;
    private readonly IEvidenceVerifier _verifier;

    public C4EvaluationService(AppDbContext db, CapsuleService capsules, IEvidenceVerifier verifier)
    {
        _db = db;
        _capsules = capsules;
        _verifier = verifier;
    }

    /// <summary>
    /// Evaluates C4 for a run. The caller owns the transaction (this
    /// method adds entities but does not save) and owns the transition
    /// (ALLOW does not complete the run by itself; DENY does not move
    /// it — the caller records the refusal). The C4 gate decision is
    /// appended to the run's gate decisions by the CALLER after this
    /// returns (so the sealed capsule's gate-decisions leaf is the
    /// evidence as it stood when checked, not the decision itself).
    /// </summary>
    public async Task<C4Evaluation> EvaluateAsync(Guid runId, CancellationToken cancellationToken)
    {
        var evaluationId = $"eval_c4_{Guid.NewGuid():N}";
        var run = await _db.Runs.FindAsync([runId], cancellationToken);
        if (run is null)
        {
            return Deny(evaluationId, null, "missing-mandatory-evidence", string.Empty, null,
                new VerificationDiagnostic(
                    "ERR_MISSING_MANDATORY_EVIDENCE", "ERROR", "Run not found.", "run"));
        }

        var mission = await _db.Missions.FindAsync([run.MissionId], cancellationToken);
        var grant = await _db.AuthorizationGrants.FindAsync([run.GrantId], cancellationToken);
        var steps = await _db.RunSteps
            .Where(s => s.RunId == runId)
            .OrderBy(s => s.StepIndex)
            .ToListAsync(cancellationToken);

        var inputsDigest = CanonicalJson.Sha256Hex(CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["runId"] = run.Id.ToString(),
            ["missionId"] = run.MissionId.ToString(),
            ["grantId"] = run.GrantId.ToString(),
            ["intakeReceiptDigest"] = mission?.ComputeSpecHash(),
            ["dagDigest"] = grant?.SpecHash,
            ["gateDecisionsDigest"] = run.GateDecisionsJson is null
                ? null
                : CanonicalJson.Sha256Hex(run.GateDecisionsJson),
        }));

        // (a) Mandatory evidence digests — real presence checks against
        // stored rows, not flag checks.
        var missing = new List<VerificationDiagnostic>();
        if (mission is null)
        {
            missing.Add(new VerificationDiagnostic(
                "ERR_MISSING_INTAKE_RECEIPT", "ERROR",
                "Mandatory intake receipt digest is missing from evidence bundle.", "intakeReceiptDigest"));
        }

        if (grant is null || string.IsNullOrWhiteSpace(grant.SpecHash))
        {
            missing.Add(new VerificationDiagnostic(
                "ERR_MISSING_DAG_SPEC", "ERROR",
                "Canonical DAG specification digest is missing.", "dagDigest"));
        }

        if (steps.Count == 0 || steps.Any(s => s.Status != "COMPLETED" || s.LogDigest is null))
        {
            missing.Add(new VerificationDiagnostic(
                "ERR_MISSING_EXEC_LOG", "ERROR",
                "Execution log and step telemetry digest is missing.", "executionLogDigest"));
        }

        if (string.IsNullOrWhiteSpace(run.GateDecisionsJson))
        {
            missing.Add(new VerificationDiagnostic(
                "ERR_MISSING_GATE_DECISIONS", "ERROR",
                "Gate decisions digest is missing.", "gateDecisionsDigest"));
        }

        if (missing.Count > 0)
        {
            return Deny(evaluationId, null, "missing-mandatory-evidence", inputsDigest, null, [.. missing]);
        }

        // (b) Seal the capsule (creates it, or returns the existing one
        // when the inputs are unchanged).
        var (capsule, sealError, sealReason) = await _capsules.SealAsync(runId, cancellationToken);
        if (capsule is null)
        {
            return Deny(evaluationId, null, "seal-refused", inputsDigest, null,
                new VerificationDiagnostic(
                    "ERR_SEAL_REFUSED", "ERROR",
                    sealError ?? "The seal was refused.",
                    sealReason ?? "seal"));
        }

        // (c) Call the verification path on the sealed capsule.
        var verification = await _verifier.VerifyCapsuleAsync(capsule.Id, cancellationToken);
        if (verification.Result != "VERIFIED")
        {
            var reasonCode = verification.Diagnostics.Any(d =>
                    d.Code == "ERR_EVIDENCE_TAMPER_DETECTED" || d.Code == "ERR_REPLAY_MISMATCH")
                ? "hash-mismatch-tamper"
                : verification.Diagnostics.Any(d => d.Code == "ERR_SIGNATURE_INVALID")
                    ? "bad-signature"
                    : "verification-failed";
            return Deny(evaluationId, capsule.Id, reasonCode, inputsDigest, capsule.EvidenceMerkleRoot,
                [.. verification.Diagnostics]);
        }

        return new C4Evaluation(
            "ALLOW",
            "seal-integrity-verified",
            evaluationId,
            capsule.Id,
            inputsDigest,
            capsule.EvidenceMerkleRoot,
            verification.Diagnostics);
    }

    private static C4Evaluation Deny(
        string evaluationId,
        Guid? capsuleId,
        string reasonCode,
        string inputsDigest,
        string? evidenceDigest,
        params VerificationDiagnostic[] diagnostics) =>
        new("DENY", reasonCode, evaluationId, capsuleId, inputsDigest, evidenceDigest, [.. diagnostics]);
}
