using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;
using MiniConcierge.Api.Services;

namespace MiniConcierge.Api.Endpoints;

/// <summary>
/// R5 run endpoints (base /api/v2/runs). Dispatch is the execution
/// boundary: the Idempotency-Key header is required, the grant is
/// revalidated server-side at the moment of the call (C1 via the seam +
/// C3), and the caller must be the grantee. Step reports are worker-only
/// (role "worker") and must present the execution receipt the API
/// derived at dispatch — a client-supplied grant is refused (R5-AC15).
/// Errors follow the §5.2 contract:
/// { error: { code, message, reasonCode?, correlationId } }.
/// </summary>
public static class RunEndpoints
{
    public static RouteGroupBuilder MapRunEndpoints(this IEndpointRouteBuilder routes)
    {
        var group = routes.MapGroup("/api/v2/runs");

        group.MapPost("/dispatch", DispatchRunAsync);
        group.MapGet("/{id:guid}", GetRunAsync);
        group.MapPost("/{id:guid}/steps", ReportStepAsync);
        group.MapPost("/{id:guid}/hold", HoldRunAsync);
        group.MapPost("/{id:guid}/resume", ResumeRunAsync);
        group.MapPost("/{id:guid}/abort", AbortRunAsync);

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

    private static async Task<IResult> DispatchRunAsync(
        DispatchRequest request,
        HttpContext http,
        MiniQueueService queue,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        if (!http.Request.Headers.TryGetValue("Idempotency-Key", out var rawKey)
            || string.IsNullOrWhiteSpace(rawKey.ToString()))
        {
            return QueueEndpoints.ErrorResult(StatusCodes.Status400BadRequest, "idempotency-key-required",
                "dispatch requires an Idempotency-Key header.", "idempotency-key-required");
        }

        var idempotencyKey = rawKey.ToString().Trim();
        var steps = (request.Steps ?? [])
            .Select(s => new DispatchStep(s.Name ?? string.Empty, s.Action ?? string.Empty, s.Input))
            .ToList();
        var (run, receipt, error, reasonCode, isReplay) = await queue.DispatchAsync(
            principal,
            request.MissionId,
            request.GrantId,
            steps,
            request.Priority ?? 50,
            idempotencyKey,
            cancellationToken);
        if (run is null)
        {
            // A grant-validity refusal is 403 with the specific reason
            // preserved (the C1 code, e.g. "grant-expired"); the error
            // code is the category "grant-invalid".
            if (MiniQueueService.IsGrantRefusal(reasonCode))
            {
                return QueueEndpoints.ErrorResult(
                    StatusCodes.Status403Forbidden, "grant-invalid", error!, reasonCode);
            }

            return reasonCode switch
            {
                "mission-not-found" or "grant-not-found" => QueueEndpoints.ErrorResult(
                    StatusCodes.Status404NotFound, reasonCode, error!, reasonCode),
                "invalid-request" or "idempotency-key-mismatch" or "grant-mission-mismatch" => QueueEndpoints.ErrorResult(
                    StatusCodes.Status400BadRequest, reasonCode, error!, reasonCode),
                _ => QueueEndpoints.ErrorResult(
                    StatusCodes.Status409Conflict, reasonCode ?? "dispatch-refused", error!, reasonCode),
            };
        }

        var created = await LoadRunResponseAsync(db, run, cancellationToken);
        var dispatchResponse = new DispatchResponse(created, receipt is null ? null : ReceiptJson.From(receipt));
        // A replay (existing run) returns 200; a fresh dispatch 201.
        return isReplay
            ? TypedResults.Ok(dispatchResponse)
            : TypedResults.Created($"/api/v2/runs/{run.Id}", dispatchResponse);
    }

    private static async Task<IResult> GetRunAsync(
        Guid id,
        HttpContext http,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var run = await db.Runs.FindAsync([id], cancellationToken);
        if (run is null)
        {
            return QueueEndpoints.ErrorResult(StatusCodes.Status404NotFound, "run-not-found",
                "run-not-found", "run-not-found");
        }

        var mission = await db.Missions.FindAsync([run.MissionId], cancellationToken);
        if (mission is null || mission.TenantId != principal.TenantId)
        {
            return QueueEndpoints.ErrorResult(StatusCodes.Status404NotFound, "run-not-found",
                "run-not-found", "run-not-found");
        }

        return TypedResults.Ok(await LoadRunResponseAsync(db, run, cancellationToken));
    }

    private static async Task<IResult> ReportStepAsync(
        Guid id,
        StepReportRequest request,
        HttpContext http,
        MiniQueueService queue,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        if (!principal.Roles.Contains(QueueEndpoints.WorkerRole))
        {
            return QueueEndpoints.ErrorResult(StatusCodes.Status403Forbidden, "worker-role-required",
                "step reports require the worker role.", "worker-role-required");
        }

        if (request.Receipt is null || string.IsNullOrWhiteSpace(request.WorkerId))
        {
            return QueueEndpoints.ErrorResult(StatusCodes.Status400BadRequest, "invalid-request",
                "a step report needs workerId and the execution receipt.", "invalid-request");
        }

        var report = new StepReport(
            request.StepIndex,
            request.Status ?? string.Empty,
            request.LogText,
            request.Artifacts,
            request.FailureKind,
            request.FailureReason);
        var (run, error, reasonCode) = await queue.ReportStepAsync(
            principal,
            request.WorkerId.Trim(),
            id,
            report,
            request.Receipt.ToReceipt(),
            cancellationToken);
        if (run is null)
        {
            return reasonCode switch
            {
                "run-not-found" => QueueEndpoints.ErrorResult(
                    StatusCodes.Status404NotFound, reasonCode, error!, reasonCode),
                "receipt-unverified" or "worker-mismatch" => QueueEndpoints.ErrorResult(
                    StatusCodes.Status403Forbidden, reasonCode, error!, reasonCode),
                "invalid-request" or "step-index-mismatch" or "step-not-found" or "invalid-artifact-encoding" => QueueEndpoints.ErrorResult(
                    StatusCodes.Status400BadRequest, reasonCode, error!, reasonCode),
                _ => QueueEndpoints.ErrorResult(
                    StatusCodes.Status409Conflict, reasonCode ?? "step-refused", error!, reasonCode),
            };
        }

        return TypedResults.Ok(await LoadRunResponseAsync(db, run, cancellationToken));
    }

    /// <summary>
    /// POST /api/v2/runs/{id}/hold. Body is optional:
    /// { "partialOutputs": &lt;any JSON value&gt; } — the partial outputs
    /// recorded at HOLD. An empty body holds with no partial outputs.
    /// </summary>
    private static async Task<IResult> HoldRunAsync(
        Guid id,
        HttpContext http,
        MiniQueueService queue,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var partialOutputs = await ReadOptionalBodyRawAsync(http, "partialOutputs", cancellationToken);
        var (run, error, reasonCode) = await queue.HoldAsync(principal, id, partialOutputs, cancellationToken);
        if (run is null)
        {
            if (MiniQueueService.IsGrantRefusal(reasonCode))
            {
                return QueueEndpoints.ErrorResult(
                    StatusCodes.Status403Forbidden, "grant-invalid", error!, reasonCode);
            }

            return reasonCode switch
            {
                "run-not-found" => QueueEndpoints.ErrorResult(
                    StatusCodes.Status404NotFound, reasonCode, error!, reasonCode),
                _ => QueueEndpoints.ErrorResult(
                    StatusCodes.Status409Conflict, reasonCode ?? "hold-refused", error!, reasonCode),
            };
        }

        return TypedResults.Ok(await LoadRunResponseAsync(db, run, cancellationToken));
    }

    private static async Task<IResult> ResumeRunAsync(
        Guid id,
        HttpContext http,
        MiniQueueService queue,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var (run, error, reasonCode) = await queue.ResumeAsync(principal, id, cancellationToken);
        if (run is null)
        {
            if (MiniQueueService.IsGrantRefusal(reasonCode))
            {
                return QueueEndpoints.ErrorResult(
                    StatusCodes.Status403Forbidden, "grant-invalid", error!, reasonCode);
            }

            return reasonCode switch
            {
                "run-not-found" => QueueEndpoints.ErrorResult(
                    StatusCodes.Status404NotFound, reasonCode, error!, reasonCode),
                _ => QueueEndpoints.ErrorResult(
                    StatusCodes.Status409Conflict, reasonCode ?? "resume-refused", error!, reasonCode),
            };
        }

        return TypedResults.Ok(await LoadRunResponseAsync(db, run, cancellationToken));
    }

    /// <summary>
    /// POST /api/v2/runs/{id}/abort. Body is optional:
    /// { "reason": "..." }. An empty body aborts with reason "aborted".
    /// </summary>
    private static async Task<IResult> AbortRunAsync(
        Guid id,
        HttpContext http,
        MiniQueueService queue,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var reason = await ReadOptionalBodyStringAsync(http, "reason", cancellationToken);
        var (run, error, reasonCode) = await queue.AbortAsync(
            principal, id, reason, cancellationToken);
        if (run is null)
        {
            return reasonCode switch
            {
                "run-not-found" => QueueEndpoints.ErrorResult(
                    StatusCodes.Status404NotFound, reasonCode, error!, reasonCode),
                "not-authorized-to-abort" => QueueEndpoints.ErrorResult(
                    StatusCodes.Status403Forbidden, reasonCode, error!, reasonCode),
                _ => QueueEndpoints.ErrorResult(
                    StatusCodes.Status409Conflict, reasonCode ?? "abort-refused", error!, reasonCode),
            };
        }

        return TypedResults.Ok(await LoadRunResponseAsync(db, run, cancellationToken));
    }

    private static async Task<RunResponse> LoadRunResponseAsync(AppDbContext db, Run run, CancellationToken cancellationToken)
    {
        var steps = await db.RunSteps
            .Where(s => s.RunId == run.Id)
            .OrderBy(s => s.StepIndex)
            .ToListAsync(cancellationToken);
        return RunResponse.From(run, steps);
    }

    /// <summary>
    /// Reads an optional string field from an optional JSON body.
    /// An empty body (or a missing/non-string field) yields null.
    /// </summary>
    private static async Task<string?> ReadOptionalBodyStringAsync(
        HttpContext http, string field, CancellationToken cancellationToken)
    {
        if (http.Request.ContentLength is null or 0)
        {
            return null;
        }

        using var doc = await JsonDocument.ParseAsync(http.Request.Body, cancellationToken: cancellationToken);
        return doc.RootElement.ValueKind == JsonValueKind.Object
            && doc.RootElement.TryGetProperty(field, out var value)
            && value.ValueKind == JsonValueKind.String
            ? value.GetString()
            : null;
    }

    /// <summary>
    /// Reads an optional field from an optional JSON body as raw JSON
    /// text (any JSON value). An empty body (or a missing field) yields
    /// null.
    /// </summary>
    private static async Task<string?> ReadOptionalBodyRawAsync(
        HttpContext http, string field, CancellationToken cancellationToken)
    {
        if (http.Request.ContentLength is null or 0)
        {
            return null;
        }

        using var doc = await JsonDocument.ParseAsync(http.Request.Body, cancellationToken: cancellationToken);
        return doc.RootElement.ValueKind == JsonValueKind.Object
            && doc.RootElement.TryGetProperty(field, out var value)
            ? value.GetRawText()
            : null;
    }
}

/// <summary>POST /api/v2/runs/dispatch body.</summary>
public sealed record DispatchRequest(
    Guid MissionId,
    Guid GrantId,
    int? Priority,
    List<DispatchStepRequest>? Steps);

/// <summary>One step of a dispatch plan.</summary>
public sealed record DispatchStepRequest(string? Name, string? Action, string? Input);

/// <summary>POST /api/v2/runs/dispatch response: the run + the execution receipt.</summary>
public sealed record DispatchResponse(RunResponse Run, ReceiptJson? Receipt);

/// <summary>POST /api/v2/runs/{id}/steps body: the step outcome + the execution receipt.</summary>
public sealed record StepReportRequest(
    int StepIndex,
    string? Status,
    string? LogText,
    List<StepArtifactInput>? Artifacts,
    string? FailureKind,
    string? FailureReason,
    string? WorkerId,
    ReceiptJson? Receipt);
