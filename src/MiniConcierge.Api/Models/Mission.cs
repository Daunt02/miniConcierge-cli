using MiniConcierge.Api.Services;

namespace MiniConcierge.Api.Models;

/// <summary>
/// A mission intake record. Minimal S1 shape: identity, objective, optional
/// scope / acceptance criteria, lifecycle status, audit timestamps, and the
/// idempotency key that made its creation safe to retry.
/// R4 adds §3.2 MissionIdentity columns (tenant_id, origin, principal_id)
/// and the spec binding (spec_version; spec hash computed from the current
/// spec fields — see <see cref="ComputeSpecHash"/>).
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

    /// <summary>
    /// R4 §3.2: tenant the mission belongs to. Nullable for pre-R4 rows;
    /// required for rows created under R4 (set from the session principal).
    /// </summary>
    public string? TenantId { get; set; }

    /// <summary>
    /// R4 §3.2: origin of the mission, recorded from the session principal
    /// ("principal:&lt;guid&gt;"). Nullable for pre-R4 rows.
    /// </summary>
    public string? Origin { get; set; }

    /// <summary>
    /// R4 §3.2: principal who created the mission. Nullable for pre-R4 rows.
    /// </summary>
    public Guid? PrincipalId { get; set; }

    /// <summary>
    /// R4 §3.4/AC7/AC10: spec version the mission is currently on ("v1").
    /// A spec change moves this to a new version and voids grants bound to
    /// the old version (checked by the C3 seam against
    /// <see cref="ComputeSpecHash()"/>).
    /// </summary>
    public required string SpecVersion { get; set; } = "v1";

    /// <summary>
    /// Canonical spec hash of the mission's CURRENT spec fields. Computed on
    /// the fly (never stored) so a spec change is visible immediately: the
    /// stored grant's <c>specHash</c> is compared against this value by the
    /// C3 seam. Null fields canonicalize as JSON null.
    /// </summary>
    public string ComputeSpecHash() => ComputeSpecHash(Objective, Scope, AcceptanceCriteria);

    public static string ComputeSpecHash(string? objective, string? scope, string? acceptanceCriteria)
    {
        var canonical = CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["objective"] = objective,
            ["scope"] = scope,
            ["acceptanceCriteria"] = acceptanceCriteria,
        });
        return CanonicalJson.Sha256Hex(canonical);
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

/// <summary>
/// GET /missions response body. R4 adds the §3.2 identity fields and the
/// spec binding (AC10: the cockpit-facing read shows the spec version
/// alongside the mission).
/// </summary>
public sealed record MissionResponse(
    Guid Id,
    string Objective,
    string? Scope,
    string? AcceptanceCriteria,
    string Status,
    DateTime CreatedAtUtc,
    DateTime UpdatedAtUtc,
    string? TenantId,
    string? Origin,
    Guid? PrincipalId,
    string SpecVersion,
    string SpecHash)
{
    public static MissionResponse From(Mission mission) => new(
        mission.Id,
        mission.Objective,
        mission.Scope,
        mission.AcceptanceCriteria,
        mission.Status,
        mission.CreatedAtUtc,
        mission.UpdatedAtUtc,
        mission.TenantId,
        mission.Origin,
        mission.PrincipalId,
        mission.SpecVersion,
        mission.ComputeSpecHash());
}
