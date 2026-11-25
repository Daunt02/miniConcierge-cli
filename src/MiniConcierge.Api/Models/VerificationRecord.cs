namespace MiniConcierge.Api.Models;

/// <summary>
/// R6 durable verification attempt: every verification attempt (pass AND
/// fail) writes one row. A FAILED attempt is a record, not a swallowed
/// error. Written in the SAME transaction as its hash-chained ledger
/// entry and its outbox row (R6-AC9).
/// </summary>
public sealed class VerificationRecord
{
    public Guid Id { get; set; }

    /// <summary>The capsule that was verified (FK to Capsule.Id).</summary>
    public Guid CapsuleId { get; set; }

    /// <summary>VERIFIED | FAILED.</summary>
    public required string Result { get; set; }

    /// <summary>The Merkle root recomputed from stored rows at verify time.</summary>
    public required string RecomputedMerkleRoot { get; set; }

    /// <summary>Whether the Ed25519 signature verified against the capsule's stored public key.</summary>
    public bool SignatureValid { get; set; }

    /// <summary>Whether replay recomputed the capsule's input/policy/output hashes from stored records.</summary>
    public bool ReplayMatches { get; set; }

    /// <summary>JSON array of {code, severity, message, path} — the failing check, with reason codes.</summary>
    public required string DiagnosticsJson { get; set; }

    public DateTime VerifiedAtUtc { get; set; }

    /// <summary>Service identity, never a client-supplied string.</summary>
    public required string VerifiedBy { get; set; }
}
