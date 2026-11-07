using Microsoft.AspNetCore.Http.HttpResults;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;

namespace MiniConcierge.Api.Endpoints;

/// <summary>
/// FIX-001-S1 mission endpoints (3 only). No auth in S1 by explicit design —
/// the API binds to localhost only (see Program.cs) and this is a slice-only
/// property, never a production design. Authorization (miniGovern) is a
/// follow-on slice.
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

    private static async Task<Results<Created<MissionResponse>, BadRequest<string>>> CreateMissionAsync(
        CreateMissionRequest request,
        HttpContext http,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var error = request.Validate();
        if (error is not null)
        {
            return TypedResults.BadRequest(error);
        }

        // Idempotency: a retry with the same key resolves to the mission
        // already accepted instead of creating a second row.
        IdempotencyKey? key = null;
        if (http.Request.Headers.TryGetValue("Idempotency-Key", out var rawKey)
            && IdempotencyKey.TryParse(rawKey.ToString(), out var parsed))
        {
            key = parsed;
            var existing = await db.Missions
                .FirstOrDefaultAsync(m => m.IdempotencyKey == key.Value, cancellationToken);
            if (existing is not null)
            {
                return TypedResults.Created(
                    $"/missions/{existing.Id}", MissionResponse.From(existing));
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
        };

        db.Missions.Add(mission);
        await db.SaveChangesAsync(cancellationToken);
        return TypedResults.Created(
            $"/missions/{mission.Id}", MissionResponse.From(mission));
    }

    private static async Task<Results<Ok<MissionResponse>, NotFound>> GetMissionAsync(
        Guid id,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var mission = await db.Missions.FindAsync([id], cancellationToken);
        return mission is null
            ? TypedResults.NotFound()
            : TypedResults.Ok(MissionResponse.From(mission));
    }

    private static async Task<Ok<List<MissionResponse>>> ListMissionsAsync(
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var missions = await db.Missions
            .OrderByDescending(m => m.CreatedAtUtc)
            .ThenByDescending(m => m.Id)
            .Select(m => MissionResponse.From(m))
            .ToListAsync(cancellationToken);
        return TypedResults.Ok(missions);
    }

    /// <summary>
    /// PostgreSQL <c>timestamptz</c> stores microsecond precision; .NET
    /// <c>DateTime</c> carries 100ns ticks. Truncating here means the POST
    /// response round-trips through the database hash-identically.
    /// </summary>
    private static DateTime TruncateToMicroseconds(DateTime value)
        => new(value.Ticks - (value.Ticks % 10), DateTimeKind.Utc);
}
