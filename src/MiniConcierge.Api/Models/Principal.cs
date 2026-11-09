namespace MiniConcierge.Api.Models;

/// <summary>
/// R4 §3.1 — a principal known to the authority. Identity is server-issued:
/// the authority assigns <see cref="TenantId"/> and <see cref="Roles"/> at
/// session creation; no client-supplied role or principal is ever trusted.
/// </summary>
public sealed class Principal
{
    /// <summary>Server-issued principal id.</summary>
    public Guid Id { get; set; }

    /// <summary>Display only. Never an identity signal.</summary>
    public required string DisplayName { get; set; }

    /// <summary>Authority-assigned tenant. Reads are scoped to it.</summary>
    public required string TenantId { get; set; }

    /// <summary>
    /// Authority-assigned roles (e.g. "requester", "approver"). Never
    /// self-selected: no endpoint accepts a role parameter (R4-AC4).
    /// </summary>
    public required string[] Roles { get; set; }

    /// <summary>How the principal authenticated (e.g. "dev-bootstrap").</summary>
    public required string AuthMethod { get; set; }

    /// <summary>
    /// SHA-256 (hex) of the opaque session token. The raw token is returned
    /// once at session creation and is never stored. O7 decision: opaque
    /// server-side sessions (see README.md — rationale recorded there).
    /// </summary>
    public required string SessionTokenHash { get; set; }

    public DateTime AuthenticatedAtUtc { get; set; }

    /// <summary>Wall-clock expiry, enforced server-side on every call.</summary>
    public DateTime SessionExpiresAtUtc { get; set; }

    public DateTime CreatedAtUtc { get; set; }

    public DateTime UpdatedAtUtc { get; set; }
}
