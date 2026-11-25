using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;

namespace MiniConcierge.Api.Services;

/// <summary>
/// R6 capsule service (seal operation). Collects the run's receipt set
/// from STORED rows (run_steps + mission + grant + run gate decisions —
/// recomputed, never trusted from a client payload), computes the Merkle
/// root, assembles the canonical capsule payload
/// (<c>portalConfigHash:policyHash:intakePlanHash:merkleRoot</c> — the TS
/// capsule-payload shape, with hashes recomputed from stored records,
/// never the TS hardcoded strings), signs the capsule digest with the
/// evidence key, stores the capsule + evidence items, and clears the
/// run's <c>C4SealPending</c> flag only on success. A seal that cannot
/// re-read a required stored record (or finds a required digest null) is
/// refused with the reason recorded — it never seals over missing
/// evidence. The seal is idempotent: the same inputs reproduce the same
/// capsule id, so a re-seal with unchanged evidence returns the existing
/// capsule instead of duplicating it (a repaired store produces a new
/// capsule id; the old capsule row remains as history).
/// </summary>
public sealed class CapsuleService
{
    /// <summary>Service identity recorded as the capsule's sealer (never a client-supplied string).</summary>
    public const string SealerIdentity = "miniEvidence-sealer-v1";

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    private readonly AppDbContext _db;
    private readonly EvidenceSigningService _signing;

    public CapsuleService(AppDbContext db, EvidenceSigningService signing)
    {
        _db = db;
        _signing = signing;
    }

    /// <summary>
    /// Seals a run's receipts into a capsule. The caller owns the
    /// transaction (this method adds entities but does not save — the
    /// caller saves once, so the capsule + evidence items + ledger entry
    /// + outbox row land atomically). Returns the capsule, or an error
    /// with a reason code when the seal is refused.
    /// </summary>
    public async Task<(Capsule? Capsule, string? Error, string? ReasonCode)> SealAsync(
        Guid runId,
        CancellationToken cancellationToken)
    {
        var run = await _db.Runs.FindAsync([runId], cancellationToken);
        if (run is null)
        {
            return (null, "run-not-found", "run-not-found");
        }

        var mission = await _db.Missions.FindAsync([run.MissionId], cancellationToken);
        if (mission is null)
        {
            return (null, "mission-not-found", "mission-not-found");
        }

        var grant = await _db.AuthorizationGrants.FindAsync([run.GrantId], cancellationToken);
        if (grant is null)
        {
            return (null, "grant-not-found", "grant-not-found");
        }

        var policy = await _db.Policies
            .FirstOrDefaultAsync(p => p.PolicyId == grant.PolicyId && p.Version == grant.PolicyVersion, cancellationToken);
        if (policy is null)
        {
            return (null, "policy-not-found: the grant's policy row is missing.", "missing-mandatory-evidence");
        }

        var steps = await _db.RunSteps
            .Where(s => s.RunId == runId)
            .OrderBy(s => s.StepIndex)
            .ToListAsync(cancellationToken);

        // Every step must be COMPLETED with a log digest — a step without
        // a receipt is missing evidence, not an empty leaf.
        if (steps.Count == 0 || steps.Any(s => s.Status != "COMPLETED" || s.LogDigest is null))
        {
            return (null, "steps-incomplete: every step must be COMPLETED with a log digest.", "missing-mandatory-evidence");
        }

        if (string.IsNullOrWhiteSpace(run.GateDecisionsJson))
        {
            return (null, "gate-decisions-missing: the run carries no gate decisions.", "missing-mandatory-evidence");
        }

        var leaves = BuildLeaves(mission, grant, run, steps, policy.PolicyHash);
        var digests = leaves.Select(l => l.Digest).ToList();
        var merkleRoot = MerkleService.ComputeMerkleRoot(digests);

        var portalConfigHash = CanonicalJson.Sha256Hex(CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["specVersion"] = mission.SpecVersion,
            ["specHash"] = mission.ComputeSpecHash(),
        }));
        var intakePlanHash = CanonicalJson.Sha256Hex(mission.ComputeSpecHash() + grant.SpecHash);
        var capsulePayload = $"{portalConfigHash}:{policy.PolicyHash}:{intakePlanHash}:{merkleRoot}";
        var capsuleDigest = CanonicalJson.Sha256Hex(capsulePayload);
        var capsuleId = $"capsule_{mission.Id}_{capsuleDigest[..12]}";

        // Idempotent re-seal: the same inputs reproduce the same capsule
        // id. Return the existing capsule; do not duplicate it.
        var existing = await _db.Capsules
            .FirstOrDefaultAsync(c => c.CapsuleId == capsuleId, cancellationToken);
        if (existing is not null)
        {
            if (run.C4SealPending)
            {
                run.C4SealPending = false;
            }

            return (existing, null, null);
        }

        var now = TruncateToMicroseconds(DateTime.UtcNow);
        var capsule = new Capsule
        {
            Id = Guid.NewGuid(),
            CapsuleId = capsuleId,
            MissionId = mission.Id,
            RunId = run.Id,
            EvidenceMerkleRoot = merkleRoot,
            CapsuleDigest = capsuleDigest,
            Signature = _signing.Sign(capsuleDigest),
            KeyId = _signing.KeyId,
            EvidencePublicKeyBase64 = _signing.PublicKeyBase64,
            SealedAtUtc = now,
            SealedBy = SealerIdentity,
            VerificationStatus = "UNVERIFIED",
        };
        _db.Capsules.Add(capsule);

        // LeafIndex is the position in the SORTED leaf order used for the
        // Merkle root — the order the root was computed over.
        var sorted = leaves.OrderBy(l => l.Digest, StringComparer.Ordinal).ToList();
        for (var i = 0; i < sorted.Count; i++)
        {
            _db.EvidenceItems.Add(new EvidenceItem
            {
                Id = Guid.NewGuid(),
                CapsuleId = capsule.Id,
                RunId = run.Id,
                LeafIndex = i,
                Kind = sorted[i].Kind,
                Digest = sorted[i].Digest,
                ContentAddress = sorted[i].Digest,
                SourceRef = sorted[i].SourceRef,
                CreatedAtUtc = now,
            });
        }

        run.C4SealPending = false;

        EvidenceAuditLog.AppendOutbox(
            _db,
            "CAPSULE_SEALED",
            capsule.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["capsuleId"] = capsule.CapsuleId,
                ["runId"] = run.Id.ToString(),
                ["missionId"] = mission.Id.ToString(),
                ["merkleRoot"] = merkleRoot,
                ["capsuleDigest"] = capsuleDigest,
                ["keyId"] = capsule.KeyId,
            }),
            correlationId: run.Id,
            causationId: null);
        await EvidenceAuditLog.AppendLedgerEntryAsync(
            _db, "CAPSULE_SEALED", capsule.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["capsuleId"] = capsule.CapsuleId,
                ["runId"] = run.Id.ToString(),
                ["missionId"] = mission.Id.ToString(),
                ["capsuleDigest"] = capsuleDigest,
                ["keyId"] = capsule.KeyId,
            }),
            cancellationToken);

        return (capsule, null, null);
    }

    /// <summary>
    /// Builds the Merkle leaf list for a run from stored rows. Shared with
    /// the verification path's recomputation — the seal and the verify
    /// MUST construct the same leaves, or verification can never pass.
    /// Leaf order here is construction order; the Merkle root is computed
    /// over the SORTED digests (MerkleService sorts), and LeafIndex is
    /// assigned after sorting (see SealAsync).
    /// </summary>
    internal static List<EvidenceLeaf> BuildLeaves(
        Mission mission,
        AuthorizationGrant grant,
        Run run,
        List<RunStep> steps,
        string policyHash)
    {
        var leaves = new List<EvidenceLeaf>
        {
            // INTAKE_RECEIPT: the mission's canonical spec hash (the
            // intake anchor digest — recomputed from the stored mission row).
            new("INTAKE_RECEIPT", null, mission.ComputeSpecHash()),

            // DAG_SPEC: the spec hash as bound by the grant (a different
            // stored row from the mission's current spec — equal while the
            // spec is unchanged, divergent after a spec change).
            new("DAG_SPEC", null, grant.SpecHash),

            // GATE_DECISIONS: SHA-256 over the canonical gate-decisions
            // JSON as stored on the run — EXCLUDING any "c4" decision.
            // The C4 verdict is appended to the run's gate decisions by
            // the CALLER after EvaluateAsync returns (completion path and
            // seal endpoint both do this), so a leaf computed over the
            // whole array would change the moment the verdict lands: the
            // seal-time root would never match any later verification,
            // every standalone verify would report tamper, and every
            // re-seal would mint a new capsule (the capsule id is derived
            // from the digest). That is the self-reference the scope's
            // replay trap warns about: the verdict about a capsule must
            // never be part of the evidence the capsule seals. The C4
            // verdict is still recorded — on the run, in the ledger, and
            // in outbox — it is simply not a leaf. The leaf therefore
            // covers the evidence as it stood when checked (dispatch-c1,
            // dispatch-c3, claim-c3, completion), stable across seal,
            // verify, and re-seal.
            new("GATE_DECISIONS", null, CanonicalJson.Sha256Hex(
                CanonicalJson.Stringify(
                    JsonSerializer.Deserialize<JsonElement>(GateDecisionsWithoutC4(run.GateDecisionsJson!))))),
        };

        // EXECUTION_LOG: one leaf per completed step's log digest
        // (digest-anchored — R5 stores the digest, not the log bytes).
        // OUTPUT_ARTIFACT: one leaf per artifact digest.
        foreach (var step in steps)
        {
            leaves.Add(new EvidenceLeaf("EXECUTION_LOG", step.StepIndex.ToString(), step.LogDigest!));
            if (!string.IsNullOrWhiteSpace(step.ArtifactDigestsJson))
            {
                var artifacts = JsonSerializer.Deserialize<List<JsonElement>>(step.ArtifactDigestsJson, JsonOptions);
                if (artifacts is not null)
                {
                    foreach (var artifact in artifacts)
                    {
                        if (artifact.ValueKind != JsonValueKind.Object
                            || !artifact.TryGetProperty("name", out var name)
                            || !artifact.TryGetProperty("sha256", out var digest))
                        {
                            continue;
                        }

                        leaves.Add(new EvidenceLeaf(
                            "OUTPUT_ARTIFACT",
                            $"{step.StepIndex}:{name.GetString()}",
                            digest.GetString()!));
                    }
                }
            }
        }

        return leaves;
    }

    /// <summary>
    /// The gate-decisions JSON with every decision whose <c>gate</c> is
    /// "c4" removed. Non-array input (never expected — gate decisions
    /// are always an array) is returned unchanged so the leaf falls back
    /// to hashing the stored value as-is.
    /// </summary>
    internal static string GateDecisionsWithoutC4(string gateDecisionsJson)
    {
        using var doc = JsonDocument.Parse(gateDecisionsJson);
        if (doc.RootElement.ValueKind != JsonValueKind.Array)
        {
            return gateDecisionsJson;
        }

        using var stream = new MemoryStream();
        using (var writer = new Utf8JsonWriter(stream))
        {
            writer.WriteStartArray();
            foreach (var element in doc.RootElement.EnumerateArray())
            {
                if (element.ValueKind == JsonValueKind.Object
                    && element.TryGetProperty("gate", out var gate)
                    && gate.ValueKind == JsonValueKind.String
                    && gate.GetString() == "c4")
                {
                    continue;
                }

                element.WriteTo(writer);
            }

            writer.WriteEndArray();
        }

        return System.Text.Encoding.UTF8.GetString(stream.ToArray());
    }

    internal static DateTime TruncateToMicroseconds(DateTime value)
        => new(value.Ticks - (value.Ticks % 10), DateTimeKind.Utc);
}

/// <summary>One Merkle leaf under construction (kind + how to re-read its source + digest).</summary>
public sealed record EvidenceLeaf(string Kind, string? SourceRef, string Digest);
