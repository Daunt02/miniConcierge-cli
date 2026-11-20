using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;
using MiniConcierge.Kernel.Contracts;

namespace MiniConcierge.Api.Services;

/// <summary>
/// R5 worker claim protocol: the claim endpoint. A worker presents its
/// identity (its session principal, role "worker" — checked by the
/// endpoint) + the grant scope it claims under; the API atomically
/// assigns the next eligible run — exactly one worker per run (a single
/// UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP LOCKED) ...
/// RETURNING id, inside a transaction; a lost race changes no state).
/// At claim the API revalidates the grant (expiry, revocation, spec
/// binding, policy version) AND runs the C3 boundary check through the
/// seam (ledger reachable, grant valid, CAS consent version matches,
/// TRANSACT disabled unless the policy enables it — the last via C1).
/// A claim with an expired/revoked grant, a stale consent version, or
/// an unreachable ledger is refused — the run stays QUEUED with the
/// reason recorded. The worker never holds the authority's signing key
/// and never issues or verifies grants itself.
/// </summary>
public sealed class RunClaimService
{
    private readonly AppDbContext _db;
    private readonly MiniGovernService _govern;
    private readonly IAuthorizationEvaluator _evaluator;
    private readonly AuthorizationReceiptService _receipts;
    private readonly MiniQueueService _queue;

    public RunClaimService(
        AppDbContext db,
        MiniGovernService govern,
        IAuthorizationEvaluator evaluator,
        AuthorizationReceiptService receipts,
        MiniQueueService queue)
    {
        _db = db;
        _govern = govern;
        _evaluator = evaluator;
        _receipts = receipts;
        _queue = queue;
    }

    /// <summary>
    /// Claims the next eligible QUEUED run under the given grant, for the
    /// given worker. Returns the run + the execution receipt (derived
    /// from the stored grant) for the worker to present on step reports.
    /// </summary>
    public async Task<(Run? Run, AuthorizationReceipt? Receipt, string? Error, string? ReasonCode)> ClaimAsync(
        Principal workerPrincipal,
        string workerId,
        Guid grantId,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(workerId) || workerId.Length > 128)
        {
            return (null, null, "workerId is required and at most 128 characters.", "invalid-request");
        }

        if (grantId == Guid.Empty)
        {
            return (null, null, "grantId is required.", "invalid-request");
        }

        // Expired leases are swept first: a crashed worker's run returns
        // to QUEUED and becomes claimable again.
        await _queue.SweepExpiredLeasesAsync(cancellationToken);

        var now = MiniQueueService.TruncateToMicroseconds(DateTime.UtcNow);
        var leaseExpiry = now.AddSeconds(_queue.ClaimLeaseSeconds);

        // Atomic claim: one statement, one row, one worker. The subquery
        // locks the next eligible row (SKIP LOCKED lets a racing worker
        // take the next row instead of blocking); the UPDATE assigns it.
        // SqlQueryRaw runs on the context's connection, enlisted in the
        // ambient transaction started below.
        await using var tx = await _db.Database.BeginTransactionAsync(cancellationToken);
        var claimedIds = await _db.Database.SqlQueryRaw<Guid>(
            "UPDATE runs " +
            "SET status = 'RUNNING', " +
            "    worker_id = {1}, " +
            "    claim_lease_expires_at_utc = {2}, " +
            "    started_at_utc = COALESCE(started_at_utc, {3}) " +
            "WHERE id = ( " +
            "    SELECT id FROM runs " +
            "    WHERE status = 'QUEUED' AND grant_id = {0} " +
            "    ORDER BY priority DESC, created_at_utc ASC, id ASC " +
            "    LIMIT 1 " +
            "    FOR UPDATE SKIP LOCKED " +
            ") " +
            "RETURNING id",
            grantId, workerId.Trim(), leaseExpiry, now)
            .ToListAsync(cancellationToken);
        var runId = claimedIds.FirstOrDefault();
        if (runId == Guid.Empty)
        {
            await tx.RollbackAsync(cancellationToken);
            return (null, null, "no-eligible-run", "no-eligible-run");
        }

        // Claim-time grant revalidation (R5-AC6/AC10): the grant is
        // evaluated FOR ITS GRANTEE (the worker is not the grantee — it
        // executes work under a grant that is valid for its grantee),
        // plus the C3 boundary check and the CAS consent-version match.
        var grant = await _db.AuthorizationGrants.FindAsync([grantId], cancellationToken);
        var mission = grant is null
            ? null
            : await _db.Missions.FindAsync([grant.MissionId], cancellationToken);
        var request = grant is null
            ? null
            : await _db.AuthorizationRequests.FindAsync([grant.RequestId], cancellationToken);
        var policy = await _govern.GetActivePolicyAsync(cancellationToken);
        var grantee = grant is null
            ? null
            : await _db.Principals.FindAsync([grant.GrantedTo], cancellationToken);
        var ledgerReachable = grant is null
            ? false
            : await _govern.LedgerReachableAsync(grant.Id, cancellationToken);

        string? refusal = null;
        if (grant is null || mission is null || request is null || grantee is null)
        {
            refusal = "grant-not-found";
        }
        else
        {
            var evaluation = _evaluator.EvaluateC1(request, grant, policy, grantee);
            if (!evaluation.Allowed)
            {
                refusal = evaluation.ReasonCode;
            }
            else if (!_evaluator.CheckC3(grant, mission, ledgerReachable))
            {
                refusal = "c3-failed";
            }
            else if (grant.ConsentVersion != request.ConsentVersion)
            {
                // CAS consent version: a revocation bumps the grant's
                // version; a stale cached copy fails the claim (AC10).
                refusal = "consent-version-stale";
            }
        }

        if (refusal is not null)
        {
            // Roll back the claim: the run stays QUEUED, unchanged. The
            // refusal is recorded as its own audit entry (AC6/AC9).
            await tx.RollbackAsync(cancellationToken);
            _queue.AppendOutbox(
                "RUN_CLAIM_REFUSED",
                runId.ToString(),
                CanonicalJson.Stringify(new Dictionary<string, object?>
                {
                    ["runId"] = runId.ToString(),
                    ["grantId"] = grantId.ToString(),
                    ["workerId"] = workerId.Trim(),
                    ["reason"] = refusal,
                }),
                correlationId: runId,
                causationId: grantId);
            await _db.SaveChangesAsync(cancellationToken);
            return (null, null, $"claim-refused: {refusal}", refusal);
        }

        // Refusal null implies grant/mission/request/grantee all loaded;
        // narrow explicitly for the compiler (and defensively).
        if (grant is null || mission is null)
        {
            await tx.RollbackAsync(cancellationToken);
            return (null, null, "grant-not-found", "grant-not-found");
        }

        // Valid: finalize the claim (the UPDATE already set the run's
        // status/worker/lease/started; the tracked load below sees it).
        var run = await _db.Runs.FindAsync([runId], cancellationToken);
        if (run is null)
        {
            await tx.RollbackAsync(cancellationToken);
            return (null, null, "run-not-found", "run-not-found");
        }

        // The worker executes in the mission's tenant: a worker session
        // from another tenant claims nothing (tenant-scoped claim).
        if (mission.TenantId != workerPrincipal.TenantId)
        {
            await tx.RollbackAsync(cancellationToken);
            return (null, null, "run-not-found", "run-not-found");
        }

        MiniQueueService.TransitionMission(mission, MissionLifecycle.Running);
        await _queue.MarkQueueItemAsync(run, eligible: false, $"claimed by {workerId.Trim()}", cancellationToken);
        MiniQueueService.AppendGateDecision(run, new Dictionary<string, object?>
        {
            ["gate"] = "claim-c3",
            ["outcome"] = "ALLOW",
            ["reasonCode"] = "c3-pass",
        });
        _queue.AppendOutbox(
            "RUN_CLAIMED",
            run.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["runId"] = run.Id.ToString(),
                ["missionId"] = run.MissionId.ToString(),
                ["grantId"] = grant.Id.ToString(),
                ["workerId"] = workerId.Trim(),
                ["claimLeaseExpiresAt"] = CanonicalJson.FormatTimestamp(leaseExpiry),
            }),
            correlationId: run.Id,
            causationId: grant.Id);

        var steps = await _db.RunSteps
            .Where(s => s.RunId == run.Id)
            .OrderBy(s => s.StepIndex)
            .ToListAsync(cancellationToken);
        if (steps.Count > 0 && steps[0].StartedAtUtc is null)
        {
            steps[0].StartedAtUtc = now;
        }

        var receipt = _receipts.DeriveReceipt(grant, MiniQueueService.ExecutionCapability);
        await _db.SaveChangesAsync(cancellationToken);
        await tx.CommitAsync(cancellationToken);
        return (run, receipt, null, null);
    }
}
