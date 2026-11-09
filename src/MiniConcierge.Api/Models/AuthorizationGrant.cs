using System.ComponentModel.DataAnnotations.Schema;
using System.Text.Json;

namespace MiniConcierge.Api.Models;

/// <summary>
/// The C1 ALLOW evaluation record bound into a grant as its
/// <see cref="AuthorizationGrant.AuthorizationEvidenceJson"/> (§3.4). A grant
/// WITHOUT a linked C1 ALLOW evaluation is invalid by construction (R4-AC8).
/// </summary>
public sealed record AuthorizationEvidence(
    Guid EvaluationId,
    string EvaluatorVersion,
    string InputsDigest,
    string ReasonCode,
    DateTime DecidedAtUtc);

/// <summary>
/// Dual-approval state carried on a grant (§3.4): whether it was required,
/// and the approvals that satisfied it (two distinct approvers, neither the
/// requester).
/// </summary>
public sealed record DualApproval(bool Required, List<Approval> Approvals);

/// <summary>
/// R4 §3.4 — the authorization grant: the issuance record (durable, in
/// Postgres, signed by miniGovern). It is the authority. The
/// <see cref="MiniConcierge.Kernel.Contracts.AuthorizationReceipt"/> is a
/// derived execution-time artifact, never the authority.
/// Status is DERIVED (ACTIVE|EXPIRED|REVOKED|SUPERSEDED), computed at read
/// time; the authority is the only writer.
/// </summary>
public sealed class AuthorizationGrant
{
    public Guid Id { get; set; }

    public Guid RequestId { get; set; }

    public Guid MissionId { get; set; }

    /// <summary>The principal the grant is issued to.</summary>
    public Guid GrantedTo { get; set; }

    /// <summary>The acting principal who called issue (operator).</summary>
    public Guid IssuedBy { get; set; }

    /// <summary>Always "miniGovern" — the issuing service.</summary>
    public required string Issuer { get; set; }

    /// <summary>Signing-key id, derived from the public key.</summary>
    public required string KeyId { get; set; }

    /// <summary>
    /// Base64 Ed25519 signature over the canonical grant body. No timestamp
    /// in the signature input. The canonical body is defined by
    /// <see cref="Services.GrantSigningService.CanonicalGrantBody(AuthorizationGrant)"/>.
    /// </summary>
    public required string Signature { get; set; }

    public DateTime IssuedAtUtc { get; set; }

    public DateTime ExpiresAtUtc { get; set; }

    /// <summary>JSONB array of capability strings.</summary>
    public required string CapabilitiesJson { get; set; }

    /// <summary>READ_ONLY | WRITE | TRANSACT.</summary>
    public required string PermittedSideEffect { get; set; }

    /// <summary>Bumped on revocation so cached copies are stale.</summary>
    public int ConsentVersion { get; set; }

    public bool IsRevoked { get; set; }

    public string? RevocationReason { get; set; }

    public DateTime? RevokedAtUtc { get; set; }

    public required string PolicyId { get; set; }

    public int PolicyVersion { get; set; }

    /// <summary>
    /// JSONB array of resource strings. A grant without target resources
    /// authorizes nothing.
    /// </summary>
    public required string TargetResourcesJson { get; set; }

    /// <summary>Canonical spec hash the grant is bound to.</summary>
    public required string SpecHash { get; set; }

    /// <summary>Spec version the grant is bound to (e.g. "v1").</summary>
    public required string SpecVersion { get; set; }

    /// <summary>JSONB <see cref="AuthorizationEvidence"/> (the C1 ALLOW record).</summary>
    public required string AuthorizationEvidenceJson { get; set; }

    /// <summary>JSONB <see cref="DualApproval"/>.</summary>
    public required string DualApprovalJson { get; set; }

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    [NotMapped]
    public List<string> Capabilities =>
        JsonSerializer.Deserialize<List<string>>(CapabilitiesJson, JsonOptions) ?? [];

    [NotMapped]
    public List<string> TargetResources =>
        JsonSerializer.Deserialize<List<string>>(TargetResourcesJson, JsonOptions) ?? [];

    [NotMapped]
    public AuthorizationEvidence? AuthorizationEvidence =>
        string.IsNullOrWhiteSpace(AuthorizationEvidenceJson)
            ? null
            : JsonSerializer.Deserialize<AuthorizationEvidence>(AuthorizationEvidenceJson, JsonOptions);

    [NotMapped]
    public DualApproval? DualApproval =>
        string.IsNullOrWhiteSpace(DualApprovalJson)
            ? null
            : JsonSerializer.Deserialize<DualApproval>(DualApprovalJson, JsonOptions);
}
