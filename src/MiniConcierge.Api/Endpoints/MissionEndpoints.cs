using Microsoft.AspNetCore.Http.HttpResults;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;
using MiniConcierge.Kernel.Contracts;

namespace MiniConcierge.Api.Endpoints;

/// <summary>
/// FIX-001-S1 mission endpoints (3 only). R4 adds session authentication
/// (enforced by the session middleware in Program.cs — no valid session →
/// 401): the principal is recorded as the mission's origin and reads are
/// tenant-scoped. Mission creation does NOT require a grant (intake
/// precedes authorization); grants are required for approve, dispatch, seal,
/// and execute. R4 also replaces the local IdempotencyKey with
/// <see cref="IdempotencyKey"/> from the Contracts project (the S1 deferral).
/// </summary>
public static class MissionEndpoints
{
    public static RouteGroupBuilder MapMissionEndpoints(this IEndpointRouteBuilder routes)
    {
        var group = routes.MapGroup("/missions");

        group.MapPost("/", CreateMissionAsync);
        group.MapGet("/{id:guid}", GetMissionAsync);
        group.MapGet("/", ListMissionsAsync);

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

    private static async Task<Results<Created<MissionResponse>, BadRequest<string>>> CreateMissionAsync(
        CreateMissionRequest request,
        HttpContext http,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var error = request.Validate();
        if (error is not null)
        {
            return TypedResults.BadRequest(error);
        }

        // Idempotency: a retry with the same key resolves to the mission
        // already accepted instead of creating a second row. The key type
        // is Contracts.IdempotencyKey (R4 lands the S1 deferral); the
        // canonical key form is "mission/slice/authorization" when built
        // via IdempotencyKey.For, but a raw header value is accepted here
        // and carried as-is for S1 compatibility.
        IdempotencyKey? key = null;
        if (http.Request.Headers.TryGetValue("Idempotency-Key", out var rawKey)
            && !string.IsNullOrWhiteSpace(rawKey.ToString()))
        {
            key = new IdempotencyKey(rawKey.ToString().Trim());
            var existing = await db.Missions
                .FirstOrDefaultAsync(m => m.IdempotencyKey == key.Value, cancellationToken);
            if (existing is not null)
            {
                var existingRuns = await LoadRunsAsync(db, existing.Id, cancellationToken);
                return TypedResults.Created(
                    $"/missions/{existing.Id}", MissionResponse.From(existing, existingRuns));
            }
        }

        var now = TruncateToMicroseconds(DateTime.UtcNow);
        var mission = new Mission
        {
            Id = Guid.NewGuid(),
            Objective = request.Objective!.Trim(),
            Scope = string.IsNullOrWhiteSpace(request.Scope) ? null : request.Scope.Trim(),
            AcceptanceCriteria = string.IsNullOrWhiteSpace(request.AcceptanceCriteria)
                ? null
                : request.AcceptanceCriteria.Trim(),
            Status = "Created",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            IdempotencyKey = key?.Value,
            TenantId = principal.TenantId,
            Origin = $"principal:{principal.Id}",
            PrincipalId = principal.Id,
            SpecVersion = "v1",
        };

        db.Missions.Add(mission);
        await db.SaveChangesAsync(cancellationToken);
        return TypedResults.Created(
            $"/missions/{mission.Id}", MissionResponse.From(mission));
    }

    /// <summary>
    /// R5: a mission read includes its run links (§5.1) — the run's id +
    /// status + execution kind + grant + C4 seal-pending state. The gate
    /// decisions are on the run read (GET /api/v2/runs/{id}); the capsule
    /// is R6's — R6 adds the latest capsule id to each run link (null
    /// while unsealed). A fresh mission has no runs (empty list).
    /// </summary>
    private static async Task<List<Run>> LoadRunsAsync(
        AppDbContext db,
        Guid missionId,
        CancellationToken cancellationToken) =>
        await db.Runs
            .Where(r => r.MissionId == missionId)
            .OrderBy(r => r.CreatedAtUtc)
            .ThenBy(r => r.Id)
            .ToListAsync(cancellationToken);

    /// <summary>
    /// R6: the latest capsule id per run (by sealed time), for the run
    /// links on mission reads. A run with no capsule maps to null.
    /// </summary>
    private static async Task<Dictionary<Guid, Guid>> LoadLatestCapsuleIdsAsync(
        AppDbContext db,
        List<Guid> runIds,
        CancellationToken cancellationToken)
    {
        if (runIds.Count == 0)
        {
            return new Dictionary<Guid, Guid>();
        }

        var capsules = await db.Capsules
            .Where(c => runIds.Contains(c.RunId))
            .OrderByDescending(c => c.SealedAtUtc)
            .ThenByDescending(c => c.Id)
            .ToListAsync(cancellationToken);
        var latest = new Dictionary<Guid, Guid>();
        foreach (var capsule in capsules)
        {
            latest.TryAdd(capsule.RunId, capsule.Id);
        }

        return latest;
    }

    private static async Task<Results<Ok<MissionResponse>, NotFound>> GetMissionAsync(
        Guid id,
        HttpContext http,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var mission = await db.Missions.FindAsync([id], cancellationToken);
        // Tenant-scoped read: a mission from another tenant (or a pre-R4
        // row with no tenant) is not visible — it reads as not found.
        if (mission is null || mission.TenantId != principal.TenantId)
        {
            return TypedResults.NotFound();
        }

        var runs = await LoadRunsAsync(db, id, cancellationToken);
        var capsuleIds = await LoadLatestCapsuleIdsAsync(db, runs.Select(r => r.Id).ToList(), cancellationToken);
        return TypedResults.Ok(MissionResponse.From(mission, runs, capsuleIds));
    }

    private static async Task<Ok<List<MissionResponse>>> ListMissionsAsync(
        HttpContext http,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var missions = await db.Missions
            .Where(m => m.TenantId == principal.TenantId)
            .OrderByDescending(m => m.CreatedAtUtc)
            .ThenByDescending(m => m.Id)
            .ToListAsync(cancellationToken);
        var missionIds = missions.Select(m => m.Id).ToList();
        var runsByMission = await db.Runs
            .Where(r => missionIds.Contains(r.MissionId))
            .OrderBy(r => r.CreatedAtUtc)
            .ThenBy(r => r.Id)
            .ToListAsync(cancellationToken);
        var capsuleIds = await LoadLatestCapsuleIdsAsync(db, runsByMission.Select(r => r.Id).ToList(), cancellationToken);
        var responses = missions
            .Select(m => MissionResponse.From(
                m,
                runsByMission.Where(r => r.MissionId == m.Id).ToList(),
                capsuleIds))
            .ToList();
        return TypedResults.Ok(responses);
    }

    /// <summary>
    /// PostgreSQL <c>timestamptz</c> stores microsecond precision; .NET
    /// <c>DateTime</c> carries 100ns ticks. Truncating here means the POST
    /// response round-trips through the database hash-identically.
    /// </summary>
    private static DateTime TruncateToMicroseconds(DateTime value)
        => new(value.Ticks - (value.Ticks % 10), DateTimeKind.Utc);
}
