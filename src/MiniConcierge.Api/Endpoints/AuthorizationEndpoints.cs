using Microsoft.AspNetCore.Http.HttpResults;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;
using MiniConcierge.Api.Services;

namespace MiniConcierge.Api.Endpoints;

/// <summary>
/// R4 authorization endpoints (10, base /api/v2/). Every endpoint except
/// POST /api/v2/auth/sessions requires a valid session — enforced by the
/// session middleware in Program.cs (no valid session → 401, state
/// unchanged). Consequential endpoints (approve/deny/issue/revoke) require
/// the acting principal to hold the "approver" role, checked server-side at
/// the moment of the call; no client-supplied role, grant, or principal is
/// ever trusted (R4-AC15). The requester may never approve their own
/// request.
/// </summary>
public static class AuthorizationEndpoints
{
    public static RouteGroupBuilder MapAuthorizationEndpoints(this IEndpointRouteBuilder routes)
    {
        var group = routes.MapGroup("/api/v2");

        group.MapPost("/auth/sessions", CreateSessionAsync);
        group.MapGet("/auth/session", GetSessionAsync);
        group.MapPost("/auth/requests", CreateRequestAsync);
        group.MapGet("/auth/requests", ListRequestsAsync);
        group.MapPost("/auth/requests/{id:guid}/approve", ApproveRequestAsync);
        group.MapPost("/auth/requests/{id:guid}/deny", DenyRequestAsync);
        group.MapPost("/auth/grants/issue", IssueGrantAsync);
        group.MapGet("/auth/grants/{id:guid}", GetGrantAsync);
        group.MapPost("/auth/grants/{id:guid}/revoke", RevokeGrantAsync);
        group.MapGet("/policy/active", GetActivePolicyAsync);

        return group;
    }

    private static Principal RequirePrincipal(HttpContext http)
    {
        if (http.Items["Principal"] is Principal principal)
        {
            return principal;
        }

        // The session middleware 401s before any handler runs when no valid
        // session exists; reaching here without one is a server error.
        throw new InvalidOperationException("No authenticated principal in scope.");
    }

    // ---- Sessions ----

    private static async Task<Results<Created<CreateSessionResponse>, BadRequest<string>, StatusCodeHttpResult>> CreateSessionAsync(
        CreateSessionRequest request,
        HttpContext http,
        MiniGovernService govern,
        CancellationToken cancellationToken)
    {
        // Dev bootstrap: env-gated and localhost-only. The API binds to
        // 127.0.0.1 only (see Program.cs); without the env flag this
        // endpoint is closed. Roles are assigned by the authority here —
        // this is the ONLY endpoint that accepts a role parameter (R4-AC4).
        if (Environment.GetEnvironmentVariable("MINIGOVERN_DEV_BOOTSTRAP") != "true")
        {
            return TypedResults.StatusCode(StatusCodes.Status403Forbidden);
        }

        if (string.IsNullOrWhiteSpace(request.DisplayName)
            || string.IsNullOrWhiteSpace(request.TenantId)
            || request.Roles is null or { Count: 0 })
        {
            return TypedResults.BadRequest("displayName, tenantId, and at least one role are required.");
        }

        if (request.DisplayName.Length > 256 || request.TenantId.Length > 128
            || request.Roles.Any(r => string.IsNullOrWhiteSpace(r) || r.Length > 64))
        {
            return TypedResults.BadRequest("displayName/tenantId/roles exceed their limits.");
        }

        var (principal, token) = await govern.CreateSessionAsync(
            request.DisplayName.Trim(),
            request.TenantId.Trim(),
            request.Roles.Select(r => r.Trim()).ToList(),
            string.IsNullOrWhiteSpace(request.AuthMethod) ? "dev-bootstrap" : request.AuthMethod.Trim(),
            cancellationToken);

        return TypedResults.Created(
            $"/api/v2/auth/session",
            new CreateSessionResponse(
                principal.Id,
                principal.DisplayName,
                principal.TenantId,
                principal.Roles.ToList(),
                token,
                principal.SessionExpiresAtUtc));
    }

    private static Ok<SessionResponse> GetSessionAsync(HttpContext http)
    {
        var principal = RequirePrincipal(http);
        return TypedResults.Ok(new SessionResponse(
            principal.Id,
            principal.DisplayName,
            principal.TenantId,
            principal.Roles.ToList(),
            principal.AuthMethod,
            principal.AuthenticatedAtUtc,
            principal.SessionExpiresAtUtc));
    }

    // ---- Requests ----

    private static async Task<Results<Created<RequestResponse>, BadRequest<string>, NotFound<string>>> CreateRequestAsync(
        CreateRequestRequest request,
        HttpContext http,
        MiniGovernService govern,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);

        if (request.MissionId == Guid.Empty
            || request.Capabilities is null or { Count: 0 }
            || request.TargetResources is null or { Count: 0 }
            || string.IsNullOrWhiteSpace(request.SideEffectClass)
            || string.IsNullOrWhiteSpace(request.RiskLevel))
        {
            return TypedResults.BadRequest(
                "missionId, capabilities, sideEffectClass, targetResources, and riskLevel are required.");
        }

        if (request.ValidUntilUtc == default)
        {
            return TypedResults.BadRequest("validUntilUtc is required.");
        }

        var (created, error) = await govern.CreateRequestAsync(
            principal,
            request.MissionId,
            request.Capabilities,
            request.SideEffectClass,
            request.TargetResources,
            request.RiskLevel,
            request.DualApprovalRequired,
            request.ValidUntilUtc,
            cancellationToken);

        if (error is not null)
        {
            return error == "mission-not-found"
                ? TypedResults.NotFound(error)
                : TypedResults.BadRequest(error);
        }

        return TypedResults.Created(
            $"/api/v2/auth/requests/{created!.Id}",
            RequestResponse.From(created));
    }

    private static async Task<Ok<List<RequestResponse>>> ListRequestsAsync(
        string? status,
        HttpContext http,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var isApprover = principal.Roles.Contains(MiniGovernService.ApproverRole);
        // Tenant-scoped list: a principal sees their own requests; an
        // approver additionally sees every request whose requester is in the
        // same tenant. Cross-tenant requests are never listed.
        var requests = await db.AuthorizationRequests
            .Join(db.Principals,
                request => request.PrincipalId,
                requester => requester.Id,
                (request, requester) => new { Request = request, RequesterTenant = requester.TenantId })
            .Where(x => x.RequesterTenant == principal.TenantId
                && (x.Request.PrincipalId == principal.Id || isApprover))
            .OrderByDescending(x => x.Request.RequestedAtUtc)
            .Select(x => x.Request)
            .ToListAsync(cancellationToken);

        var filtered = string.IsNullOrWhiteSpace(status)
            ? requests
            : requests.Where(r => DerivedRequestStatus(r) == status.ToUpperInvariant()).ToList();
        return TypedResults.Ok(filtered.Select(RequestResponse.From).ToList());
    }

    private static async Task<Results<Ok<RequestResponse>, NotFound<string>, BadRequest<string>, StatusCodeHttpResult>> ApproveRequestAsync(
        Guid id,
        HttpContext http,
        MiniGovernService govern,
        CancellationToken cancellationToken)
    {
        var approver = RequirePrincipal(http);
        var (request, error) = await govern.ApproveRequestAsync(id, approver, cancellationToken);
        if (error is not null)
        {
            return error switch
            {
                "request-not-found" => TypedResults.NotFound(error),
                "not-approver" or "self-approval-forbidden" => TypedResults.StatusCode(StatusCodes.Status403Forbidden),
                _ => TypedResults.BadRequest(error),
            };
        }

        return TypedResults.Ok(RequestResponse.From(request!));
    }

    private static async Task<Results<Ok<RequestResponse>, NotFound<string>, BadRequest<string>, StatusCodeHttpResult>> DenyRequestAsync(
        Guid id,
        DenyRequestRequest request,
        HttpContext http,
        MiniGovernService govern,
        CancellationToken cancellationToken)
    {
        var approver = RequirePrincipal(http);
        if (string.IsNullOrWhiteSpace(request.Reason))
        {
            return TypedResults.BadRequest("reason is required.");
        }

        var (denied, error) = await govern.DenyRequestAsync(id, approver, request.Reason.Trim(), cancellationToken);
        if (error is not null)
        {
            return error switch
            {
                "request-not-found" => TypedResults.NotFound(error),
                "not-approver" => TypedResults.StatusCode(StatusCodes.Status403Forbidden),
                _ => TypedResults.BadRequest(error),
            };
        }

        return TypedResults.Ok(RequestResponse.From(denied!));
    }

    // ---- Grants ----

    private static async Task<Results<Ok<GrantResponse>, NotFound<string>, BadRequest<string>, StatusCodeHttpResult>> IssueGrantAsync(
        IssueGrantRequest request,
        HttpContext http,
        MiniGovernService govern,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var issuer = RequirePrincipal(http);
        var (grant, error) = await govern.IssueGrantAsync(request.RequestId, issuer, cancellationToken);
        if (error is not null)
        {
            return error switch
            {
                "request-not-found" or "mission-not-found" or "requester-not-found" => TypedResults.NotFound(error),
                "not-approver" => TypedResults.StatusCode(StatusCodes.Status403Forbidden),
                _ => TypedResults.BadRequest(error),
            };
        }

        return TypedResults.Ok(await GrantResponse.FromAsync(grant!, govern, cancellationToken));
    }

    private static async Task<Results<Ok<GrantResponse>, NotFound>> GetGrantAsync(
        Guid id,
        HttpContext http,
        MiniGovernService govern,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        RequirePrincipal(http);
        var grant = await db.AuthorizationGrants.FindAsync([id], cancellationToken);
        if (grant is null)
        {
            return TypedResults.NotFound();
        }

        return TypedResults.Ok(await GrantResponse.FromAsync(grant, govern, cancellationToken));
    }

    private static async Task<Results<Ok<GrantResponse>, NotFound<string>, BadRequest<string>, StatusCodeHttpResult>> RevokeGrantAsync(
        Guid id,
        RevokeGrantRequest request,
        HttpContext http,
        MiniGovernService govern,
        CancellationToken cancellationToken)
    {
        var revoker = RequirePrincipal(http);
        if (string.IsNullOrWhiteSpace(request.Reason))
        {
            return TypedResults.BadRequest("reason is required.");
        }

        var (grant, error) = await govern.RevokeGrantAsync(id, revoker, request.Reason.Trim(), cancellationToken);
        if (error is not null)
        {
            return error switch
            {
                "grant-not-found" => TypedResults.NotFound(error),
                "not-approver" => TypedResults.StatusCode(StatusCodes.Status403Forbidden),
                _ => TypedResults.BadRequest(error),
            };
        }

        return TypedResults.Ok(await GrantResponse.FromAsync(grant!, govern, cancellationToken));
    }

    // ---- Policy ----

    private static async Task<Ok<PolicyResponse>> GetActivePolicyAsync(
        HttpContext http,
        MiniGovernService govern,
        CancellationToken cancellationToken)
    {
        RequirePrincipal(http);
        var policy = await govern.GetActivePolicyAsync(cancellationToken);
        return TypedResults.Ok(new PolicyResponse(
            policy.PolicyId,
            policy.Version,
            policy.PolicyHash,
            policy.EvaluatorVersions,
            policy.ForbiddenCapabilities,
            policy.TransactEnabled));
    }

    /// <summary>Derived request status: a PENDING request past validUntil reads EXPIRED.</summary>
    private static string DerivedRequestStatus(AuthorizationRequest request) =>
        request.Status == "PENDING" && DateTime.UtcNow > request.ValidUntilUtc
            ? "EXPIRED"
            : request.Status;
}

/// <summary>POST /api/v2/auth/sessions body. The ONLY endpoint that accepts roles (R4-AC4).</summary>
public sealed record CreateSessionRequest(
    string? DisplayName,
    string? TenantId,
    List<string>? Roles,
    string? AuthMethod);

public sealed record CreateSessionResponse(
    Guid PrincipalId,
    string DisplayName,
    string TenantId,
    List<string> Roles,
    string SessionToken,
    DateTime SessionExpiresAtUtc);

public sealed record SessionResponse(
    Guid PrincipalId,
    string DisplayName,
    string TenantId,
    List<string> Roles,
    string AuthMethod,
    DateTime AuthenticatedAtUtc,
    DateTime SessionExpiresAtUtc);

public sealed record CreateRequestRequest(
    Guid MissionId,
    List<string>? Capabilities,
    string? SideEffectClass,
    List<string>? TargetResources,
    string? RiskLevel,
    bool DualApprovalRequired,
    DateTime ValidUntilUtc);

public sealed record DenyRequestRequest(string? Reason);

public sealed record IssueGrantRequest(Guid RequestId);

public sealed record RevokeGrantRequest(string? Reason);

public sealed record RequestResponse(
    Guid Id,
    Guid MissionId,
    Guid PrincipalId,
    List<string> Capabilities,
    string SideEffectClass,
    List<string> TargetResources,
    string RiskLevel,
    string Status,
    DateTime RequestedAtUtc,
    DateTime? DecidedAtUtc,
    Guid? DecidedBy,
    string? Rationale,
    DateTime ValidUntilUtc,
    int ConsentVersion,
    Guid? AuthorizationGrantId,
    string PolicyId,
    int PolicyVersion,
    bool DualApprovalRequired,
    List<Approval> Approvals,
    string SpecHash,
    string SpecVersion)
{
    public static RequestResponse From(AuthorizationRequest request) => new(
        request.Id,
        request.MissionId,
        request.PrincipalId,
        request.Capabilities,
        request.SideEffectClass,
        request.TargetResources,
        request.RiskLevel,
        request.Status == "PENDING" && DateTime.UtcNow > request.ValidUntilUtc ? "EXPIRED" : request.Status,
        request.RequestedAtUtc,
        request.DecidedAtUtc,
        request.DecidedBy,
        request.Rationale,
        request.ValidUntilUtc,
        request.ConsentVersion,
        request.AuthorizationGrantId,
        request.PolicyId,
        request.PolicyVersion,
        request.DualApprovalRequired,
        request.Approvals,
        request.SpecHash,
        request.SpecVersion);
}

public sealed record GrantResponse(
    Guid Id,
    Guid RequestId,
    Guid MissionId,
    Guid GrantedTo,
    Guid IssuedBy,
    string Issuer,
    string KeyId,
    string Signature,
    bool SignatureValid,
    string PublicKey,
    DateTime IssuedAtUtc,
    DateTime ExpiresAtUtc,
    List<string> Capabilities,
    string PermittedSideEffect,
    int ConsentVersion,
    string Status,
    string? RevocationReason,
    DateTime? RevokedAtUtc,
    string PolicyId,
    int PolicyVersion,
    List<string> TargetResources,
    string SpecHash,
    string SpecVersion,
    AuthorizationEvidence? AuthorizationEvidence,
    DualApproval? DualApproval)
{
    public static async Task<GrantResponse> FromAsync(
        AuthorizationGrant grant,
        MiniGovernService govern,
        CancellationToken cancellationToken)
    {
        var status = await govern.ComputeGrantStatusAsync(grant, cancellationToken);
        return new GrantResponse(
            grant.Id,
            grant.RequestId,
            grant.MissionId,
            grant.GrantedTo,
            grant.IssuedBy,
            grant.Issuer,
            grant.KeyId,
            grant.Signature,
            govern.Signing.VerifyGrant(grant),
            govern.Signing.PublicKeyBase64,
            grant.IssuedAtUtc,
            grant.ExpiresAtUtc,
            grant.Capabilities,
            grant.PermittedSideEffect,
            grant.ConsentVersion,
            status,
            grant.RevocationReason,
            grant.RevokedAtUtc,
            grant.PolicyId,
            grant.PolicyVersion,
            grant.TargetResources,
            grant.SpecHash,
            grant.SpecVersion,
            grant.AuthorizationEvidence,
            grant.DualApproval);
    }
}

public sealed record PolicyResponse(
    string PolicyId,
    int Version,
    string PolicyHash,
    Dictionary<string, string> EvaluatorVersions,
    List<string> ForbiddenCapabilities,
    bool TransactEnabled);
