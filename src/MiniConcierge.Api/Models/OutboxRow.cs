namespace MiniConcierge.Api.Models;

/// <summary>
/// R4 §5.2 — the transactional outbox row. The atomic-write rule: a state
/// change and its outbox row land in the SAME transaction; no transition
/// without its outbox row. The relay (in-order publication) is deferred —
/// rows accumulate with <see cref="PublishedAtUtc"/> null until the relay
/// slice exists; that deferral is recorded, not hidden.
/// </summary>
public sealed class OutboxRow
{
    /// <summary>outboxId.</summary>
    public Guid Id { get; set; }

    /// <summary>Monotonic, from the outbox_rows_sequence_seq sequence.</summary>
    public long Sequence { get; set; }

    /// <summary>
    /// AUTHORIZATION_REQUESTED | AUTHORIZATION_GRANTED |
    /// AUTHORIZATION_DENIED | AUTHORIZATION_REVOKED.
    /// </summary>
    public required string EventType { get; set; }

    /// <summary>The aggregate the event is about (request or grant id).</summary>
    public required string AggregateId { get; set; }

    /// <summary>Canonical JSON payload (see CanonicalJson).</summary>
    public required string Payload { get; set; }

    public Guid? CorrelationId { get; set; }

    public Guid? CausationId { get; set; }

    public DateTime CreatedAtUtc { get; set; }

    /// <summary>Null until the relay publishes the row (relay is deferred).</summary>
    public DateTime? PublishedAtUtc { get; set; }
}
