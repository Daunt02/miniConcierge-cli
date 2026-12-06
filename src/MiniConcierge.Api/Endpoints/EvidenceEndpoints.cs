using Microsoft.AspNetCore.Http.HttpResults;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;
using MiniConcierge.Api.Services;

namespace MiniConcierge.Api.Endpoints;

/// <summary>
/// R6 evidence endpoints (base /api/v2/). The seal/verify endpoints are
/// request surfaces only: the C4 gate decision is made server-side at the
/// transition by <see cref="C4EvaluationService"/> — no client-supplied
/// capsule, signature, or verification result is ever trusted (R6-AC13).
/// Every seal/verify call is re-validated server-side at the moment of
/// the call; the cockpit never seals directly. Replay is an operation of
/// the verification service, exercised through the verify endpoint and
/// the acceptance tests — it has no separate endpoint (R6 slice decision,
/// recorded in the receipt).
/// Errors follow the §5.2 contract:
/// { error: { code, message, reasonCode?, correlationId } }.
/// </summary>
public static class EvidenceEndpoints
{
    public static RouteGroupBuilder MapEvidenceEndpoints(this IEndpointRouteBuilder routes)
    {
        var group = routes.MapGroup("/api/v2");

        group.MapPost("/runs/{id:guid}/seal", SealRunAsync);
        group.MapGet("/capsules/{id:guid}", GetCapsuleAsync);
        group.MapGet("/capsules", ListCapsulesAsync);
        group.MapPost("/capsules/{id:guid}/verify", VerifyCapsuleAsync);
        group.MapGet("/evidence/public-key", GetPublicKeyAsync);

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

    /// <summary>
    /// POST /api/v2/runs/{id}/seal — request the C4 seal for a run whose
    /// steps passed and receipts are captured. Invokes the C4 check; on
    /// ALLOW creates (or returns) the capsule and completes the run; on
    /// DENY the run does NOT complete (stays RUNNING with C4SealPending
    /// true, refusal recorded) and the response carries the decision +
    /// reason code + diagnostics (409). Requires the grantee or an
    /// approver (same rule as abort — a seal is a consequential act, not
    /// a read).
    /// </summary>
    private static async Task<IResult> SealRunAsync(
        Guid id,
        HttpContext http,
        MiniQueueService queue,
        C4EvaluationService c4,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var (run, mission, error, reasonCode) = await queue.LoadRunForLifecycleAsync(principal, id, cancellationToken);
        if (run is null)
        {
            return QueueEndpoints.ErrorResult(StatusCodes.Status404NotFound, reasonCode!, error!, reasonCode);
        }

        var grant = await db.AuthorizationGrants.FindAsync([run.GrantId], cancellationToken);
        var isGrantee = grant is not null && grant.GrantedTo == principal.Id;
        if (!isGrantee && !principal.Roles.Contains(MiniGovernService.ApproverRole))
        {
            return QueueEndpoints.ErrorResult(StatusCodes.Status403Forbidden, "not-authorized-to-seal",
                "seal requires the grantee or an approver.", "not-authorized-to-seal");
        }

        if (run.Status is not (MissionLifecycle.Running or MissionLifecycle.Queued or MissionLifecycle.Completed))
        {
            return QueueEndpoints.ErrorResult(StatusCodes.Status409Conflict, "invalid-transition",
                $"cannot seal a run in status {run.Status}.", "invalid-transition");
        }

        var evaluation = await c4.EvaluateAsync(run.Id, cancellationToken);
        MiniQueueService.AppendGateDecision(run, new Dictionary<string, object?>
        {
            ["gate"] = "c4",
            ["outcome"] = evaluation.Outcome,
            ["reasonCode"] = evaluation.ReasonCode,
            ["evaluationId"] = evaluation.EvaluationId,
            ["capsuleId"] = evaluation.CapsuleId?.ToString(),
        });

        if (evaluation.Outcome != "ALLOW")
        {
            // Refusal: the run does NOT complete; C4SealPending stays
            // true; the reason + diagnostics are recorded on the run and
            // in an outbox row. No state is lost.
            run.C4SealPending = true;
            queue.AppendOutbox(
                "C4_COMPLETION_REFUSED",
                run.Id.ToString(),
                CanonicalJson.Stringify(new Dictionary<string, object?>
                {
                    ["runId"] = run.Id.ToString(),
                    ["missionId"] = run.MissionId.ToString(),
                    ["reasonCode"] = evaluation.ReasonCode,
                    ["evaluationId"] = evaluation.EvaluationId,
                    ["diagnostics"] = evaluation.Diagnostics.Select(d => new Dictionary<string, object?>
                    {
                        ["code"] = d.Code,
                        ["severity"] = d.Severity,
                        ["message"] = d.Message,
                        ["path"] = d.Path,
                    }).ToList(),
                }),
                correlationId: run.Id,
                causationId: null);
            await db.SaveChangesAsync(cancellationToken);
            return QueueEndpoints.ErrorResult(
                StatusCodes.Status409Conflict, "c4-denied",
                $"C4 denied: {evaluation.ReasonCode}.", evaluation.ReasonCode);
        }

        Capsule? capsule = null;
        if (evaluation.CapsuleId is not null)
        {
            capsule = await db.Capsules.FindAsync([evaluation.CapsuleId.Value], cancellationToken);
        }

        if (run.Status != MissionLifecycle.Completed)
        {
            var steps = await db.RunSteps
                .Where(s => s.RunId == run.Id)
                .OrderBy(s => s.StepIndex)
                .ToListAsync(cancellationToken);
            await queue.CompleteSealedRunAsync(run, mission!, steps, cancellationToken);
        }

        await db.SaveChangesAsync(cancellationToken);
        return TypedResults.Ok(new SealResponse(
            C4DecisionResponse.From(evaluation, run.MissionId),
            capsule is null ? null : CapsuleResponse.From(capsule, null)));
    }

    /// <summary>
    /// GET /api/v2/capsules/{id} — read one capsule (Merkle root, digest,
    /// signature, keyId, verification status + latest verification).
    /// Tenant-scoped through the capsule's mission.
    /// </summary>
    private static async Task<Results<Ok<CapsuleResponse>, NotFound>> GetCapsuleAsync(
        Guid id,
        HttpContext http,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var capsule = await db.Capsules.FindAsync([id], cancellationToken);
        if (capsule is null)
        {
            return TypedResults.NotFound();
        }

        var mission = await db.Missions.FindAsync([capsule.MissionId], cancellationToken);
        if (mission is null || mission.TenantId != principal.TenantId)
        {
            return TypedResults.NotFound();
        }

        var latest = await db.VerificationRecords
            .Where(v => v.CapsuleId == capsule.Id)
            .OrderByDescending(v => v.VerifiedAtUtc)
            .FirstOrDefaultAsync(cancellationToken);
        return TypedResults.Ok(CapsuleResponse.From(capsule, latest));
    }

    /// <summary>
    /// GET /api/v2/capsules?missionId= — list capsules for a mission,
    /// newest first. Tenant-scoped through the mission.
    /// </summary>
    private static async Task<Results<Ok<List<CapsuleResponse>>, NotFound, BadRequest<string>>> ListCapsulesAsync(
        Guid? missionId,
        HttpContext http,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        if (missionId is null)
        {
            return TypedResults.BadRequest("missionId is required.");
        }

        var mission = await db.Missions.FindAsync([missionId.Value], cancellationToken);
        if (mission is null || mission.TenantId != principal.TenantId)
        {
            return TypedResults.NotFound();
        }

        var capsules = await db.Capsules
            .Where(c => c.MissionId == missionId.Value)
            .OrderByDescending(c => c.SealedAtUtc)
            .ThenByDescending(c => c.Id)
            .ToListAsync(cancellationToken);
        var capsuleIds = capsules.Select(c => c.Id).ToList();
        var latestByCapsule = await db.VerificationRecords
            .Where(v => capsuleIds.Contains(v.CapsuleId))
            .OrderByDescending(v => v.VerifiedAtUtc)
            .ToListAsync(cancellationToken);
        var responses = capsules
            .Select(c => CapsuleResponse.From(
                c,
                latestByCapsule.FirstOrDefault(v => v.CapsuleId == c.Id)))
            .ToList();
        return TypedResults.Ok(responses);
    }

    /// <summary>
    /// POST /api/v2/capsules/{id}/verify — run the verification path on a
    /// capsule (recompute + signature check + replay). Returns the real
    /// verdict (200 with VERIFIED or FAILED — a FAILED verification is a
    /// result, not an error) and persists the attempt (verification
    /// record + hash-chained ledger entry + outbox row, same transaction).
    /// </summary>
    private static async Task<Results<Ok<VerifyResponse>, NotFound>> VerifyCapsuleAsync(
        Guid id,
        HttpContext http,
        IEvidenceVerifier verifier,
        AppDbContext db,
        CancellationToken cancellationToken)
    {
        var principal = RequirePrincipal(http);
        var capsule = await db.Capsules.FindAsync([id], cancellationToken);
        if (capsule is null)
        {
            return TypedResults.NotFound();
        }

        var mission = await db.Missions.FindAsync([capsule.MissionId], cancellationToken);
        if (mission is null || mission.TenantId != principal.TenantId)
        {
            return TypedResults.NotFound();
        }

        var outcome = await verifier.VerifyCapsuleAsync(capsule.Id, cancellationToken);
        await db.SaveChangesAsync(cancellationToken);
        return TypedResults.Ok(new VerifyResponse(
            outcome.CapsuleId,
            outcome.Result,
            outcome.RecomputedMerkleRoot,
            outcome.SignatureValid,
            outcome.ReplayMatches,
            outcome.Diagnostics.Select(d => new DiagnosticResponse(d.Code, d.Severity, d.Message, d.Path)).ToList()));
    }

    /// <summary>
    /// GET /api/v2/evidence/public-key — the evidence public key, so any
    /// consumer can verify a capsule signature without the API's help.
    /// </summary>
    private static Ok<PublicKeyResponse> GetPublicKeyAsync(EvidenceSigningService signing) =>
        TypedResults.Ok(new PublicKeyResponse(signing.KeyId, signing.PublicKeyBase64, "Ed25519"));
}

/// <summary>POST /api/v2/runs/{id}/seal + C4 decision response.</summary>
public sealed record SealResponse(C4DecisionResponse Decision, CapsuleResponse? Capsule);

/// <summary>The C4 gate decision (TS C4EvaluationOutput decision shape, with the TS simulation artifacts removed).</summary>
public sealed record C4DecisionResponse(
    string GateId,
    string EvaluationId,
    Guid MissionId,
    string EvaluatorVersion,
    string Outcome,
    string ReasonCode,
    string InputsDigest,
    string? EvidenceDigest,
    Guid? CapsuleId,
    List<DiagnosticResponse> Diagnostics)
{
    public static C4DecisionResponse From(C4Evaluation evaluation, Guid missionId) => new(
        "C4",
        evaluation.EvaluationId,
        missionId,
        C4EvaluationService.EvaluatorVersion,
        evaluation.Outcome,
        evaluation.ReasonCode,
        evaluation.InputsDigest,
        evaluation.EvidenceDigest,
        evaluation.CapsuleId,
        evaluation.Diagnostics.Select(d => new DiagnosticResponse(d.Code, d.Severity, d.Message, d.Path)).ToList());
}

/// <summary>One verification diagnostic in a response.</summary>
public sealed record DiagnosticResponse(string Code, string Severity, string Message, string? Path);

/// <summary>POST /api/v2/capsules/{id}/verify response.</summary>
public sealed record VerifyResponse(
    Guid CapsuleId,
    string Result,
    string RecomputedMerkleRoot,
    bool SignatureValid,
    bool ReplayMatches,
    List<DiagnosticResponse> Diagnostics);

/// <summary>GET /api/v2/evidence/public-key response.</summary>
public sealed record PublicKeyResponse(string KeyId, string PublicKeyBase64, string Algorithm);
