using Microsoft.AspNetCore.Http.HttpResults;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;
using MiniConcierge.Api.Services;
using MiniConcierge.Kernel.Contracts;

namespace MiniConcierge.Api.Endpoints;

/// <summary>
/// R5 queue endpoints (base /api/v2/). The queue is tenant-scoped: a
/// principal sees only the queue items for missions in their tenant.
/// Claim requires the "worker" role (checked server-side here — an
/// operator session cannot claim, and a worker session cannot dispatch).
/// Worker identity is the R4 opaque session (O7): the worker
/// authenticates with a session token provisioned by an operator
/// (roles ["worker"]) and placed in the worker's env; revocation is the
/// existing session revocation (a revoked/expired worker session claims
/// nothing — the middleware 401s before any handler runs).
/// </summary>
public static class QueueEndpoints
{
    public const string WorkerRole = "worker";

    public static RouteGroupBuilder MapQueueEndpoints(this IEndpointRouteBuilder routes)
    {
        var group = routes.MapGroup("/api/v2/queue");

        group.MapGet("/items", ListQueueItemsAsync);
        group.MapPost("/claim", ClaimRunAsync);

        return group;
    }

    private static Principal RequirePrincipal(HttpContext http)
    {
        if (http.Items["Principal"] is Principal principal)
        {
            return principal;
        }

        throw new InvalidOperationException("No authenticated principal in scope.");
    }

    private static async Task<Ok<List<QueueItemResponse>>> ListQueueItemsAsync(
        HttpContext http,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var items = await db.QueueItems
            .Join(db.Missions,
                item => item.MissionId,
                mission => mission.Id,
                (item, mission) => new { Item = item, MissionTenant = mission.TenantId })
            .Where(x => x.MissionTenant == principal.TenantId)
            .Select(x => x.Item)
            .ToListAsync(cancellationToken);
        var runIds = items.Select(i => i.RunId).ToList();
        var runStatuses = await db.Runs
            .Where(r => runIds.Contains(r.Id))
            .ToDictionaryAsync(r => r.Id, r => r.Status, cancellationToken);

        // Queue ordering: priority DESC, enqueued ASC. Positions are
        // recomputed live (1-based); the stored Position is the enqueue
        // snapshot.
        var ordered = items
            .OrderByDescending(i => i.Priority)
            .ThenBy(i => i.EnqueuedAtUtc)
            .ThenBy(i => i.Id)
            .ToList();
        var responses = ordered
            .Select((item, index) => QueueItemResponse.From(
                item,
                index + 1,
                runStatuses.TryGetValue(item.RunId, out var status) ? status : "UNKNOWN"))
            .ToList();
        return TypedResults.Ok(responses);
    }

    private static async Task<IResult> ClaimRunAsync(
        ClaimRequest request,
        HttpContext http,
        RunClaimService claims,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        if (!principal.Roles.Contains(WorkerRole))
        {
            return ErrorResult(StatusCodes.Status403Forbidden, "worker-role-required",
                "claim requires the worker role.", "worker-role-required");
        }

        var (run, receipt, error, reasonCode) = await claims.ClaimAsync(
            principal,
            request.WorkerId ?? string.Empty,
            request.GrantId,
            cancellationToken);
        if (run is null || receipt is null)
        {
            return reasonCode switch
            {
                "no-eligible-run" => ErrorResult(StatusCodes.Status404NotFound, "no-eligible-run",
                    error!, reasonCode),
                "invalid-request" => ErrorResult(StatusCodes.Status400BadRequest, "invalid-request",
                    error!, reasonCode),
                _ => ErrorResult(StatusCodes.Status403Forbidden, "claim-refused",
                    error!, reasonCode),
            };
        }

        var steps = await db.RunSteps
            .Where(s => s.RunId == run.Id)
            .OrderBy(s => s.StepIndex)
            .ToListAsync(cancellationToken);
        return TypedResults.Ok(new ClaimResponse(
            RunResponse.From(run, steps),
            ReceiptJson.From(receipt)));
    }

    internal static IResult ErrorResult(int statusCode, string code, string message, string? reasonCode)
    {
        var correlationId = Guid.NewGuid().ToString();
        return TypedResults.Json(
            new { error = new { code, message, reasonCode, correlationId } },
            statusCode: statusCode);
    }
}

/// <summary>POST /api/v2/queue/claim body: the grant scope the worker claims under + its worker id.</summary>
public sealed record ClaimRequest(Guid GrantId, string? WorkerId);

/// <summary>POST /api/v2/queue/claim response: the claimed run + the execution receipt to present on step reports.</summary>
public sealed record ClaimResponse(RunResponse Run, ReceiptJson Receipt);

/// <summary>
/// The execution receipt as JSON (round-trips exactly: the worker echoes
/// this object in step reports, and the API reconstructs the
/// AuthorizationReceipt from it and verifies it against the stored grant).
/// </summary>
public sealed record ReceiptJson(
    string Id,
    string Issuer,
    DateTimeOffset IssuedAt,
    DateTimeOffset ExpiresAt,
    string Capability,
    string Scope,
    string Signature)
{
    public static ReceiptJson From(AuthorizationReceipt receipt) => new(
        receipt.Id.Value,
        receipt.Issuer,
        receipt.IssuedAt,
        receipt.ExpiresAt,
        receipt.Capability.Value,
        receipt.Scope,
        receipt.Signature);

    public AuthorizationReceipt ToReceipt() => new(
        new AuthorizationId(Id),
        Issuer,
        IssuedAt,
        ExpiresAt,
        new CapabilityId(Capability),
        Scope,
        Signature);
}
