using System.ComponentModel.DataAnnotations.Schema;
using System.Text.Json;

namespace MiniConcierge.Api.Models;

/// <summary>
/// R4 §3.5 — an authority policy version. Policy versions are immutable;
/// grants under an old version fail revalidation. The baseline policy is
/// ensured at startup when the table is empty (see Program.cs); it is
/// system configuration, not seed data — no principals, requests, or
/// grants are ever seeded.
/// </summary>
public sealed class Policy
{
    public Guid Id { get; set; }

    /// <summary>Policy identity, e.g. "sec-baseline-c0c4-ratified".</summary>
    public required string PolicyId { get; set; }

    public int Version { get; set; }

    /// <summary>
    /// Real SHA-256 of the canonical policy document. Today it is the
    /// constant SHA-256 of the literal string
    /// 'policy:sec-baseline-c0c4-ratified'.
    /// </summary>
    public required string PolicyHash { get; set; }

    /// <summary>JSONB {"C0":"r4-seam-1", ...} — evaluator versions as data.</summary>
    public required string EvaluatorVersionsJson { get; set; }

    /// <summary>JSONB array of forbidden capability strings (data, not code).</summary>
    public required string ForbiddenCapabilitiesJson { get; set; }

    /// <summary>Default false. TRANSACT requires it to be true.</summary>
    public bool TransactEnabled { get; set; }

    /// <summary>Exactly one policy row is active at a time.</summary>
    public bool IsActive { get; set; }

    public DateTime CreatedAtUtc { get; set; }

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    [NotMapped]
    public Dictionary<string, string> EvaluatorVersions =>
        JsonSerializer.Deserialize<Dictionary<string, string>>(EvaluatorVersionsJson, JsonOptions)
        ?? new Dictionary<string, string>();

    [NotMapped]
    public List<string> ForbiddenCapabilities =>
        JsonSerializer.Deserialize<List<string>>(ForbiddenCapabilitiesJson, JsonOptions) ?? [];
}
