namespace MiniConcierge.Api.Models;

/// <summary>
/// A mission intake record. Minimal S1 shape: identity, objective, optional
/// scope / acceptance criteria, lifecycle status, audit timestamps, and the
/// idempotency key that made its creation safe to retry.
/// </summary>
public sealed class Mission
{
    public Guid Id { get; set; }

    public required string Objective { get; set; }

    public string? Scope { get; set; }

    public string? AcceptanceCriteria { get; set; }

    /// <summary>S1 only ever stores "Created" — no state machine yet.</summary>
    public required string Status { get; set; }

    public DateTime CreatedAtUtc { get; set; }

    public DateTime UpdatedAtUtc { get; set; }

    /// <summary>Value of the Idempotency-Key header, if one was supplied.</summary>
    public string? IdempotencyKey { get; set; }
}

/// <summary>
/// Idempotency key carried on POST /missions.
/// NOTE (FIX-001-S1): the scope asked to reuse
/// <c>MiniConcierge.Kernel.Contracts.IdempotencyKey</c>, but that project is
/// NOT present on the slice base (origin/main f0501ac — the C# contracts
/// exist only on the tapchannel-ingress/slice-ii branch). The reference is
/// deferred to a follow-on slice; this local record carries the same
/// single-string semantics for S1.
/// </summary>
public sealed record IdempotencyKey(string Value)
{
    public static bool TryParse(string? raw, out IdempotencyKey key)
    {
        key = null!;
        if (string.IsNullOrWhiteSpace(raw))
        {
            return false;
        }

        key = new IdempotencyKey(raw.Trim());
        return true;
    }
}

/// <summary>POST /missions request body.</summary>
public sealed record CreateMissionRequest(
    string? Objective,
    string? Scope,
    string? AcceptanceCriteria)
{
    /// <summary>Returns null when valid, else a human-readable error.</summary>
    public string? Validate()
    {
        if (string.IsNullOrWhiteSpace(Objective))
        {
            return "objective is required and must not be blank.";
        }

        if (Objective!.Length > 2000)
        {
            return "objective must be at most 2000 characters.";
        }

        if (Scope is { Length: > 8000 })
        {
            return "scope must be at most 8000 characters.";
        }

        if (AcceptanceCriteria is { Length: > 8000 })
        {
            return "acceptanceCriteria must be at most 8000 characters.";
        }

        return null;
    }
}

/// <summary>GET /missions response body.</summary>
public sealed record MissionResponse(
    Guid Id,
    string Objective,
    string? Scope,
    string? AcceptanceCriteria,
    string Status,
    DateTime CreatedAtUtc,
    DateTime UpdatedAtUtc)
{
    public static MissionResponse From(Mission mission) => new(
        mission.Id,
        mission.Objective,
        mission.Scope,
        mission.AcceptanceCriteria,
        mission.Status,
        mission.CreatedAtUtc,
        mission.UpdatedAtUtc);
}
