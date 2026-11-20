using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using MiniConcierge.Api.Models;

namespace MiniConcierge.Api.Services;

/// <summary>
/// R5 run receipts → miniEvidence (handoff defined here, verification is
/// R6). Step completion records the step's log digest + artifact digests
/// on the run step — SHA-256 over the BYTES, never over constant strings.
/// The digest IS the content address. A receipt without bytes behind its
/// digests is an error, not a record.
/// </summary>
public sealed class RunReceiptService
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    /// <summary>SHA-256 hex over the log text's UTF-8 bytes.</summary>
    public static string ComputeLogDigest(string logText) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(logText))).ToLowerInvariant();

    /// <summary>SHA-256 hex over artifact bytes.</summary>
    public static string ComputeArtifactDigest(byte[] bytes) =>
        Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();

    /// <summary>
    /// The C4 completion-gate contract (defined here, built in R6). The
    /// §4 transition table requires RUNNING → COMPLETED to have "all steps
    /// pass; receipts captured; C4 seal requested and ALLOW". R4's seam
    /// defines only EvaluateC1/CheckC3 — there is no C4 in the seam. This
    /// method evaluates the gate and implements the first two conjuncts;
    /// the C4 conjunct is recorded as NOT YET ENFORCED, with the reason
    /// (R6 owns the verification path). A run completes in R5 when all
    /// steps pass and receipts are captured; the C4 seal request is
    /// recorded as an explicit pending item for R6, and R5's acceptance
    /// test does not claim C4 verification — that claim is R6's.
    /// </summary>
    public static CompletionGateResult EvaluateCompletionGate(Run run, List<RunStep> steps)
    {
        var stepsPass = steps.Count > 0 && steps.All(s => s.Status == "COMPLETED");
        // A run with no steps completes vacuously on the steps conjunct
        // (there is nothing to fail); the receipts conjunct still holds
        // (there is nothing to capture). Both are recorded as such.
        if (steps.Count == 0)
        {
            stepsPass = true;
        }

        var receiptsCaptured = steps
            .Where(s => s.Status == "COMPLETED")
            .All(s => s.LogDigest is not null);
        return new CompletionGateResult(
            StepsPass: stepsPass,
            ReceiptsCaptured: receiptsCaptured,
            C4RequestedAndAllow: false,
            C4Enforced: false,
            C4PendingReason: "C4 verification is owned by R6 (evidence verification slice); " +
                "the seam defines only EvaluateC1/CheckC3. The C4 seal request is recorded " +
                "as pending on the completed run (Run.C4SealPending).",
            CanComplete: stepsPass && receiptsCaptured);
    }

    /// <summary>
    /// The terminal receipt set: the capsule inputs R6 verifies — step
    /// digests + gate-decisions digest + intake anchor digest. The intake
    /// anchor is the mission's canonical spec hash (the mission's intake
    /// record, hashed). The C4 seal is recorded as pending, never as
    /// granted.
    /// </summary>
    public static string BuildTerminalReceiptSet(Run run, List<RunStep> steps, Mission mission)
    {
        var gateDecisionsDigest = run.GateDecisionsJson is null
            ? CanonicalJson.Sha256Hex("[]")
            : CanonicalJson.Sha256Hex(CanonicalJson.Stringify(
                JsonSerializer.Deserialize<JsonElement>(run.GateDecisionsJson)));
        return CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["runId"] = run.Id.ToString(),
            ["missionId"] = run.MissionId.ToString(),
            ["grantId"] = run.GrantId.ToString(),
            ["receiptId"] = run.ReceiptId,
            ["executionKind"] = run.ExecutionKind,
            ["stepDigests"] = steps.Select(s => new Dictionary<string, object?>
            {
                ["stepIndex"] = s.StepIndex,
                ["name"] = s.Name,
                ["logDigest"] = s.LogDigest,
                ["artifactDigests"] = s.ArtifactDigestsJson is null
                    ? null
                    : JsonSerializer.Deserialize<JsonElement>(s.ArtifactDigestsJson),
            }).ToList(),
            ["gateDecisionsDigest"] = gateDecisionsDigest,
            ["intakeAnchorDigest"] = mission.ComputeSpecHash(),
            ["c4SealPending"] = run.C4SealPending,
        });
    }
}

/// <summary>
/// The completion-gate evaluation. <see cref="CompletionGateResult.CanComplete"/>
/// is true only on the two conjuncts R5 implements; the C4 conjunct is
/// always NOT YET ENFORCED in R5 (see RunReceiptService).
/// </summary>
public sealed record CompletionGateResult(
    bool StepsPass,
    bool ReceiptsCaptured,
    bool C4RequestedAndAllow,
    bool C4Enforced,
    string C4PendingReason,
    bool CanComplete);
