namespace MiniConcierge.Api.Models;

/// <summary>
/// R4 §5.3 — the minimal authority audit ledger. Append-only and
/// hash-chained: hash(i) = SHA256(hash(i-1) + canonicalPayload). The genesis
/// entry's previous hash is 64 zeros. Used ONLY for authority audit entries
/// in this slice (today: revocation entries, R4-AC9). The general
/// ledger/evidence store remains R3/R6's; R6 extends this table and does not
/// redesign it.
/// </summary>
public sealed class LedgerEntry
{
    public Guid Id { get; set; }

    /// <summary>Monotonic, from the ledger_entries_sequence_seq sequence.</summary>
    public long Sequence { get; set; }

    /// <summary>e.g. "AUTHORIZATION_REVOKED".</summary>
    public required string EntryType { get; set; }

    /// <summary>The aggregate this entry is about (grant id).</summary>
    public required string AggregateId { get; set; }

    /// <summary>Canonical JSON payload (see CanonicalJson).</summary>
    public required string CanonicalPayload { get; set; }

    /// <summary>Previous entry's hash (hex); 64 zeros for genesis.</summary>
    public required string PreviousHash { get; set; }

    /// <summary>SHA-256 hex of (previousHash + canonicalPayload), UTF-8.</summary>
    public required string Hash { get; set; }

    public DateTime CreatedAtUtc { get; set; }
}
