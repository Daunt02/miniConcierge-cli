using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;

namespace MiniConcierge.Api.Services;

/// <summary>
/// One verification diagnostic: the failing (or passing) check, with a
/// reason code. Severity ERROR means the check failed; INFO records a
/// check that passed (the record carries the full check list, not only
/// the failure).
/// </summary>
public sealed record VerificationDiagnostic(string Code, string Severity, string Message, string? Path);

/// <summary>
/// The frozen C4 evaluation interface (R6 freezes it; the evaluator port
/// E1 adopts it and replaces the internals behind it — R6's callers do
/// not change). This is the evidence-verification implementation, NOT the
/// ported evaluator. Covers: verify a capsule, recompute a Merkle root,
/// verify a signature, replay a capsule.
/// </summary>
public interface IEvidenceVerifier
{
    /// <summary>
    /// Runs the full verification path on a capsule and persists the
    /// attempt (verification record + hash-chained ledger entry + outbox
    /// row, in the caller's transaction — this method adds entities but
    /// does not save). NEVER returns VERIFIED without recomputing the
    /// leaves, the root, the signature, and the replay from stored rows.
    /// </summary>
    Task<VerificationOutcome> VerifyCapsuleAsync(Guid capsuleId, CancellationToken cancellationToken);

    /// <summary>Recomputes a Merkle root over leaf digests (sorted, pairwise SHA-256).</summary>
    string RecomputeMerkleRoot(IEnumerable<string> leafDigests);

    /// <summary>Verifies a base64 signature over a capsule digest against a base64 public key.</summary>
    bool VerifySignature(string capsuleDigest, string signatureBase64, string publicKeyBase64);

    /// <summary>
    /// Replays a capsule: recomputes its input/policy/output hashes from
    /// stored records (mission, grant, policy, run, steps) and compares
    /// them to the stored capsule. No self-comparison: a value is never
    /// compared against itself. Tampering a stored record fails replay.
    /// </summary>
    Task<ReplayOutcome> ReplayCapsuleAsync(Guid capsuleId, CancellationToken cancellationToken);
}

/// <summary>The verification path's verdict (persisted as a VerificationRecord).</summary>
public sealed record VerificationOutcome(
    Guid CapsuleId,
    string Result,
    string RecomputedMerkleRoot,
    bool SignatureValid,
    bool ReplayMatches,
    List<VerificationDiagnostic> Diagnostics,
    Guid VerificationRecordId);

/// <summary>The replay's verdict: every capsule input recomputed from stored records, compared to the stored capsule.</summary>
public sealed record ReplayOutcome(
    bool Matches,
    string RecomputedMerkleRoot,
    string RecomputedCapsuleDigest,
    List<VerificationDiagnostic> Diagnostics);

/// <summary>
/// R6 verification path — the single verification path. No caller may
/// construct a verification result by hand. NEVER returns VERIFIED
/// without performing all four steps: (1) re-read every evidence leaf's
/// source from stored rows and recompute its digest; (2) recompute the
/// Merkle root from the recomputed leaves and compare it to the
/// capsule's recorded root; (3) verify the Ed25519 signature against the
/// capsule's STORED public key; (4) replay the capsule's input/policy/
/// output hashes from stored records (no self-comparison). A hardcoded
/// 'VERIFIED' string anywhere in this path is a defect — proven absent
/// by grep in the acceptance test (R6-AC5).
/// </summary>
public sealed class EvidenceVerificationService : IEvidenceVerifier
{
    /// <summary>Service identity recorded as the verifier (never a client-supplied string).</summary>
    public const string VerifierIdentity = "miniEvidence-verifier-v1";

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    private readonly AppDbContext _db;
    private readonly EvidenceSigningService _signing;

    public EvidenceVerificationService(AppDbContext db, EvidenceSigningService signing)
    {
        _db = db;
        _signing = signing;
    }

    public string RecomputeMerkleRoot(IEnumerable<string> leafDigests) =>
        MerkleService.ComputeMerkleRoot(leafDigests);

    public bool VerifySignature(string capsuleDigest, string signatureBase64, string publicKeyBase64) =>
        _signing.VerifyWithKey(capsuleDigest, signatureBase64, publicKeyBase64);

    public async Task<VerificationOutcome> VerifyCapsuleAsync(Guid capsuleId, CancellationToken cancellationToken)
    {
        var capsule = await _db.Capsules.FindAsync([capsuleId], cancellationToken);
        if (capsule is null)
        {
            throw new InvalidOperationException($"capsule-not-found: {capsuleId}");
        }

        var diagnostics = new List<VerificationDiagnostic>();

        // (1) Re-read every leaf's source from stored rows and recompute.
        var run = await _db.Runs.FindAsync([capsule.RunId], cancellationToken);
        var mission = run is null ? null : await _db.Missions.FindAsync([run.MissionId], cancellationToken);
        var grant = run is null ? null : await _db.AuthorizationGrants.FindAsync([run.GrantId], cancellationToken);
        var policy = grant is null
            ? null
            : await _db.Policies.FirstOrDefaultAsync(
                p => p.PolicyId == grant.PolicyId && p.Version == grant.PolicyVersion, cancellationToken);
        var steps = await _db.RunSteps
            .Where(s => s.RunId == capsule.RunId)
            .OrderBy(s => s.StepIndex)
            .ToListAsync(cancellationToken);
        // Stored evidence items: the seal and the verification run in
        // ONE transaction in the C4 path, so the items the seal just
        // added are not yet in the database — a plain query would return
        // none and every seal would "fail" verification. Union the
        // change tracker's Local entries (Added, in insertion order)
        // with the queried rows. (Standalone verify: the items are
        // saved, Local is empty for the capsule, the query alone
        // suffices.)
        var storedItems = await _db.EvidenceItems
            .Where(e => e.CapsuleId == capsule.Id)
            .OrderBy(e => e.LeafIndex)
            .ToListAsync(cancellationToken);
        foreach (var local in _db.EvidenceItems.Local.Where(e => e.CapsuleId == capsule.Id))
        {
            if (storedItems.All(s => s.Id != local.Id))
            {
                storedItems.Add(local);
            }
        }

        storedItems = storedItems.OrderBy(e => e.LeafIndex).ToList();

        var leavesMatch = true;
        List<string> recomputedDigests;
        if (run is null || mission is null || grant is null || policy is null)
        {
            leavesMatch = false;
            diagnostics.Add(new VerificationDiagnostic(
                "ERR_MISSING_MANDATORY_EVIDENCE", "ERROR",
                "A required stored record (run, mission, grant, or policy) is missing; leaves cannot be recomputed.",
                "run|mission|grant|policy"));
            recomputedDigests = [];
        }
        else
        {
            var recomputed = CapsuleService.BuildLeaves(mission, grant, run, steps, policy.PolicyHash);
            recomputedDigests = recomputed.Select(l => l.Digest).ToList();
            var storedDigests = storedItems.Select(e => e.Digest).ToList();
            if (!recomputedDigests.OrderBy(d => d, StringComparer.Ordinal)
                    .SequenceEqual(storedDigests.OrderBy(d => d, StringComparer.Ordinal)))
            {
                leavesMatch = false;
                diagnostics.Add(new VerificationDiagnostic(
                    "ERR_EVIDENCE_TAMPER_DETECTED", "ERROR",
                    "Recomputed leaf digests do not match the stored evidence items — a stored record was tampered with, or a leaf's bytes are missing.",
                    "evidenceItems"));
            }
            else
            {
                diagnostics.Add(new VerificationDiagnostic(
                    "LEAVES_RECOMPUTED", "INFO",
                    $"All {recomputedDigests.Count} leaf digests recomputed from stored rows and matched.",
                    "evidenceItems"));
            }
        }

        // (2) Recompute the Merkle root and compare it to the recorded root.
        var recomputedRoot = MerkleService.ComputeMerkleRoot(recomputedDigests);
        var rootMatches = leavesMatch && recomputedRoot == capsule.EvidenceMerkleRoot;
        if (!rootMatches)
        {
            diagnostics.Add(new VerificationDiagnostic(
                "ERR_EVIDENCE_TAMPER_DETECTED", "ERROR",
                $"Recomputed Merkle root {recomputedRoot} does not match the capsule's recorded root {capsule.EvidenceMerkleRoot}.",
                "evidenceMerkleRoot"));
        }
        else
        {
            diagnostics.Add(new VerificationDiagnostic(
                "MERKLE_ROOT_MATCHED", "INFO",
                "Recomputed Merkle root matches the capsule's recorded root.",
                "evidenceMerkleRoot"));
        }

        // (3) Verify the Ed25519 signature against the capsule's STORED
        // public key (not the currently configured key — a capsule sealed
        // under a retired key still verifies).
        var signatureValid = _signing.VerifyWithKey(capsule.CapsuleDigest, capsule.Signature, capsule.EvidencePublicKeyBase64);
        if (!signatureValid)
        {
            diagnostics.Add(new VerificationDiagnostic(
                "ERR_SIGNATURE_INVALID", "ERROR",
                "The capsule signature does not verify against the capsule's stored public key.",
                "signature"));
        }
        else
        {
            diagnostics.Add(new VerificationDiagnostic(
                "SIGNATURE_VALID", "INFO",
                "The capsule signature verifies against the capsule's stored public key.",
                "signature"));
        }

        // (4) Replay the capsule's input/policy/output hashes from stored records.
        var replay = await ReplayCapsuleAsync(capsule.Id, cancellationToken);
        diagnostics.AddRange(replay.Diagnostics);

        var verified = leavesMatch && rootMatches && signatureValid && replay.Matches;
        var result = verified ? "VERIFIED" : "FAILED";
        var now = TruncateToMicroseconds(DateTime.UtcNow);

        var record = new VerificationRecord
        {
            Id = Guid.NewGuid(),
            CapsuleId = capsule.Id,
            Result = result,
            RecomputedMerkleRoot = recomputedRoot,
            SignatureValid = signatureValid,
            ReplayMatches = replay.Matches,
            DiagnosticsJson = CanonicalJson.Stringify(diagnostics.Select(d => new Dictionary<string, object?>
            {
                ["code"] = d.Code,
                ["severity"] = d.Severity,
                ["message"] = d.Message,
                ["path"] = d.Path,
            }).ToList()),
            VerifiedAtUtc = now,
            VerifiedBy = VerifierIdentity,
        };
        _db.VerificationRecords.Add(record);
        capsule.VerificationStatus = result;

        var eventType = verified ? "CAPSULE_VERIFIED" : "CAPSULE_VERIFICATION_FAILED";
        EvidenceAuditLog.AppendOutbox(
            _db,
            eventType,
            capsule.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["capsuleId"] = capsule.CapsuleId,
                ["runId"] = capsule.RunId.ToString(),
                ["missionId"] = capsule.MissionId.ToString(),
                ["result"] = result,
                ["recomputedMerkleRoot"] = recomputedRoot,
                ["signatureValid"] = signatureValid,
                ["replayMatches"] = replay.Matches,
            }),
            correlationId: capsule.RunId,
            causationId: null);
        await EvidenceAuditLog.AppendLedgerEntryAsync(
            _db, eventType, capsule.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["capsuleId"] = capsule.CapsuleId,
                ["runId"] = capsule.RunId.ToString(),
                ["missionId"] = capsule.MissionId.ToString(),
                ["result"] = result,
                ["recomputedMerkleRoot"] = recomputedRoot,
            }),
            cancellationToken);

        return new VerificationOutcome(
            capsule.Id, result, recomputedRoot, signatureValid, replay.Matches, diagnostics, record.Id);
    }

    public async Task<ReplayOutcome> ReplayCapsuleAsync(Guid capsuleId, CancellationToken cancellationToken)
    {
        var capsule = await _db.Capsules.FindAsync([capsuleId], cancellationToken);
        if (capsule is null)
        {
            throw new InvalidOperationException($"capsule-not-found: {capsuleId}");
        }

        var diagnostics = new List<VerificationDiagnostic>();
        var run = await _db.Runs.FindAsync([capsule.RunId], cancellationToken);
        var mission = run is null ? null : await _db.Missions.FindAsync([run.MissionId], cancellationToken);
        var grant = run is null ? null : await _db.AuthorizationGrants.FindAsync([run.GrantId], cancellationToken);
        var policy = grant is null
            ? null
            : await _db.Policies.FirstOrDefaultAsync(
                p => p.PolicyId == grant.PolicyId && p.Version == grant.PolicyVersion, cancellationToken);
        var steps = await _db.RunSteps
            .Where(s => s.RunId == capsule.RunId)
            .OrderBy(s => s.StepIndex)
            .ToListAsync(cancellationToken);

        if (run is null || mission is null || grant is null || policy is null)
        {
            diagnostics.Add(new VerificationDiagnostic(
                "ERR_MISSING_MANDATORY_EVIDENCE", "ERROR",
                "Replay cannot recompute: a required stored record (run, mission, grant, or policy) is missing.",
                "run|mission|grant|policy"));
            return new ReplayOutcome(false, string.Empty, string.Empty, diagnostics);
        }

        // Recompute the capsule's inputs from stored records — never read
        // them back from the capsule itself (no self-comparison).
        var leaves = CapsuleService.BuildLeaves(mission, grant, run, steps, policy.PolicyHash);
        var recomputedRoot = MerkleService.ComputeMerkleRoot(leaves.Select(l => l.Digest));
        var portalConfigHash = CanonicalJson.Sha256Hex(CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["specVersion"] = mission.SpecVersion,
            ["specHash"] = mission.ComputeSpecHash(),
        }));
        var intakePlanHash = CanonicalJson.Sha256Hex(mission.ComputeSpecHash() + grant.SpecHash);
        var capsulePayload = $"{portalConfigHash}:{policy.PolicyHash}:{intakePlanHash}:{recomputedRoot}";
        var recomputedDigest = CanonicalJson.Sha256Hex(capsulePayload);

        var matches = recomputedRoot == capsule.EvidenceMerkleRoot
            && recomputedDigest == capsule.CapsuleDigest;
        if (!matches)
        {
            diagnostics.Add(new VerificationDiagnostic(
                "ERR_REPLAY_MISMATCH", "ERROR",
                "Replay recomputed a different Merkle root or capsule digest than the stored capsule — a stored record was tampered with after sealing.",
                "capsuleDigest"));
        }
        else
        {
            diagnostics.Add(new VerificationDiagnostic(
                "REPLAY_MATCHED", "INFO",
                "Replay recomputed the capsule digest from stored records and matched.",
                "capsuleDigest"));
        }

        return new ReplayOutcome(matches, recomputedRoot, recomputedDigest, diagnostics);
    }

    internal static DateTime TruncateToMicroseconds(DateTime value)
        => new(value.Ticks - (value.Ticks % 10), DateTimeKind.Utc);
}

/// <summary>
/// Shared audit appends for the evidence services (R4's rule, reused):
/// hash-chained ledger entries + transactional outbox rows. One
/// implementation — CapsuleService, EvidenceVerificationService, and
/// C4EvaluationService all append through here so the rule cannot drift
/// between the seal and verify paths. (MiniQueueService carries the same
/// rule for the queue paths; the two cannot share a helper without a
/// service-graph cycle — MiniQueueService depends on the C4 check — so
/// the rule is implemented once here, with this comment as the link.)
/// </summary>
internal static class EvidenceAuditLog
{
    internal static void AppendOutbox(
        AppDbContext db,
        string eventType,
        string aggregateId,
        string canonicalPayload,
        Guid? correlationId,
        Guid? causationId)
    {
        db.OutboxRows.Add(new OutboxRow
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

    /// <summary>
    /// Hash-chained ledger append (R4's rule, reused): hash(i) =
    /// SHA256(hash(i-1) + canonicalPayload); genesis previous hash is 64
    /// zeros. In-transaction chain: entries added earlier in THIS
    /// transaction are not yet in the database, so the DB query alone
    /// would chain every entry in one transaction to the same previous
    /// hash (the seal + verify + complete sequence appends three entries
    /// in one transaction). The in-flight tail is the last ADDED entry
    /// in this transaction, ordered by CreatedAtUtc — the true append
    /// order. Two earlier forms were WRONG and are recorded so they are
    /// not reintroduced: (a) <c>Local.LastOrDefault()</c> — DbSet.Local
    /// does NOT guarantee insertion order (observed live 2026-11-25: in
    /// the seal+verify+complete triple every entry chained to the
    /// pre-transaction tail); (b) max-Sequence as the DB tail — the
    /// database-assigned Sequence reflects EF's insert order at
    /// SaveChanges, not the order entries were added (observed live:
    /// two same-transaction entries swapped sequence order, so the next
    /// transaction's tail query picked the wrong predecessor). The DB
    /// fallback therefore orders by CreatedAtUtc, then Sequence as a
    /// tiebreak. (The cross-request race is pre-existing R5 behavior,
    /// unchanged.)
    /// </summary>
    internal static async Task AppendLedgerEntryAsync(
        AppDbContext db,
        string entryType,
        string aggregateId,
        string canonicalPayload,
        CancellationToken cancellationToken)
    {
        var localAdded = db.LedgerEntries.Local
            .Where(e => db.Entry(e).State == EntityState.Added)
            .OrderByDescending(e => e.CreatedAtUtc)
            .FirstOrDefault();
        string previousHash;
        if (localAdded is not null)
        {
            previousHash = localAdded.Hash;
        }
        else
        {
            var last = await db.LedgerEntries
                .OrderByDescending(e => e.CreatedAtUtc)
                .ThenByDescending(e => e.Sequence)
                .FirstOrDefaultAsync(cancellationToken);
            previousHash = last?.Hash ?? new string('0', 64);
        }

        var hash = CanonicalJson.Sha256Hex(previousHash + canonicalPayload);
        db.LedgerEntries.Add(new LedgerEntry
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

    internal static DateTime TruncateToMicroseconds(DateTime value)
        => new(value.Ticks - (value.Ticks % 10), DateTimeKind.Utc);
}
