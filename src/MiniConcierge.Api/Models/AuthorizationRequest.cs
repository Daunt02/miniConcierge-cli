using System.ComponentModel.DataAnnotations.Schema;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace MiniConcierge.Api.Models;

/// <summary>
/// One approver's approval on an authorization request (§3.3). Stored as a
/// JSONB array on the request; two distinct approvers, neither the requester,
/// are required when <see cref="AuthorizationRequest.DualApprovalRequired"/>
/// is true.
/// </summary>
public sealed record Approval(Guid ApproverPrincipalId, DateTime DecidedAtUtc);

/// <summary>
/// R4 §3.3 — an authorization request. Created by a principal, decided by
/// the authority. <see cref="Status"/> is PENDING|APPROVED|DENIED|REVOKED|
/// EXPIRED; a request past <see cref="ValidUntilUtc"/> cannot be approved.
/// </summary>
public sealed class AuthorizationRequest
{
    public Guid Id { get; set; }

    public Guid MissionId { get; set; }

    /// <summary>The requesting principal. May never approve their own request.</summary>
    public Guid PrincipalId { get; set; }

    /// <summary>JSONB array of capability strings (e.g. "mission.approve").</summary>
    public required string CapabilitiesJson { get; set; }

    /// <summary>READ_ONLY | WRITE | TRANSACT.</summary>
    public required string SideEffectClass { get; set; }

    /// <summary>JSONB array of resource strings (e.g. "mission:&lt;guid&gt;").</summary>
    public required string TargetResourcesJson { get; set; }

    /// <summary>LOW | MEDIUM | HIGH.</summary>
    public required string RiskLevel { get; set; }

    public required string Status { get; set; }

    public DateTime RequestedAtUtc { get; set; }

    public DateTime? DecidedAtUtc { get; set; }

    public Guid? DecidedBy { get; set; }

    public string? Rationale { get; set; }

    /// <summary>Enforced: an expired request cannot be approved.</summary>
    public DateTime ValidUntilUtc { get; set; }

    public int ConsentVersion { get; set; }

    public Guid? AuthorizationGrantId { get; set; }

    public required string PolicyId { get; set; }

    public int PolicyVersion { get; set; }

    public bool DualApprovalRequired { get; set; }

    /// <summary>JSONB array of <see cref="Approval"/>.</summary>
    public required string ApprovalsJson { get; set; }

    /// <summary>Canonical spec hash of the mission at request time.</summary>
    public required string SpecHash { get; set; }

    /// <summary>Spec version of the mission at request time (e.g. "v1").</summary>
    public required string SpecVersion { get; set; }

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    [NotMapped]
    public List<string> Capabilities =>
        JsonSerializer.Deserialize<List<string>>(CapabilitiesJson, JsonOptions) ?? [];

    [NotMapped]
    public List<string> TargetResources =>
        JsonSerializer.Deserialize<List<string>>(TargetResourcesJson, JsonOptions) ?? [];

    [NotMapped]
    public List<Approval> Approvals =>
        JsonSerializer.Deserialize<List<Approval>>(ApprovalsJson, JsonOptions) ?? [];

    public static string ToJson<T>(T value) => JsonSerializer.Serialize(value, JsonOptions);
}
