using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;
using MiniConcierge.Kernel.Contracts;

namespace MiniConcierge.Api.Services;

/// <summary>
/// R5 miniQueue service (in the API): admission, dispatch, hold/resume/
/// abort, retry/dead-letter, fan-out enforcement, ordering. Every state
/// transition writes its outbox row in the SAME transaction as the state
/// change (§5.2 atomic-write rule); the relay is deferred. Terminal
/// transitions also append a hash-chained ledger entry (R4's
/// ledger_entries table + hash-chain rule, reused — no new ledger table).
/// The dispatch gate is R4's contract (grant validity + C3 + idempotency),
/// enforced here by calling <see cref="MiniGovernService.RevalidateGrantAsync"/>
/// and the seam — R5 defines no evaluator logic of its own.
/// </summary>
public sealed class MiniQueueService
{
    public const string ExecutionCapability = "mission.execute";

    /// <summary>Fan-out capability form: "mission.fanout:&lt;n&gt;" (n = max concurrent runs).</summary>
    public const string FanOutCapabilityPrefix = "mission.fanout:";

    /// <summary>
    /// Reason codes that mean "the grant is invalid" (every C1 denial the
    /// seam can return, plus the C3 failure). All map to 403 at the
    /// endpoints; the specific code is preserved in the error's reasonCode
    /// and in the MISSION_BLOCKED outbox row. (Found by the live API
    /// sequence: an expired grant returned "grant-expired", which the
    /// endpoint's narrow switch had mapped to 409 instead of 403.)
    /// </summary>
    public static readonly HashSet<string> GrantRefusalReasonCodes = new(StringComparer.Ordinal)
    {
        "grant-invalid", "capability-not-granted", "c3-failed",
        "forbidden-capability", "grant-required", "unknown-side-effect-class",
        "missing-evidence", "bad-signature", "grant-revoked", "grant-expired",
        "policy-version-mismatch", "mission-mismatch", "request-mismatch",
        "not-grantee", "side-effect-mismatch", "dual-approval-unsatisfied",
        "transact-disabled", "resource-not-granted",
    };

    /// <summary>True when the reason code is a grant-validity refusal (403 at the endpoints).</summary>
    public static bool IsGrantRefusal(string? reasonCode) =>
        reasonCode is not null && GrantRefusalReasonCodes.Contains(reasonCode);

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    private static readonly string[] ActiveRunStatuses =
        [MissionLifecycle.Queued, MissionLifecycle.Running, MissionLifecycle.Hold, MissionLifecycle.Retrying];

    private readonly AppDbContext _db;
    private readonly MiniGovernService _govern;
    private readonly AuthorizationReceiptService _receipts;
    private readonly IAuthorizationReceiptVerifier _receiptVerifier;
    private readonly C4EvaluationService _c4;

    public MiniQueueService(
        AppDbContext db,
        MiniGovernService govern,
        AuthorizationReceiptService receipts,
        IAuthorizationReceiptVerifier receiptVerifier,
        C4EvaluationService c4,
        IConfiguration configuration)
    {
        _db = db;
        _govern = govern;
        _receipts = receipts;
        _receiptVerifier = receiptVerifier;
        _c4 = c4;
        ClaimLeaseSeconds = configuration.GetValue("Queue:ClaimLeaseSeconds", 60);
        HeartbeatIntervalSeconds = configuration.GetValue("Queue:HeartbeatIntervalSeconds", 15);
        MaxStepRetries = configuration.GetValue("Queue:MaxStepRetries", 3);
        MaxExecutionDurationSeconds = configuration.GetValue("Queue:MaxExecutionDurationSeconds", 3600);
        FanOutDefaultEnabled = configuration.GetValue("Queue:FanOutDefaultEnabled", false);
    }

    /// <summary>Claim lease duration in seconds (slice decision, recorded in the receipt).</summary>
    public int ClaimLeaseSeconds { get; }

    /// <summary>Heartbeat interval in seconds (slice decision; the heartbeat is the step report).</summary>
    public int HeartbeatIntervalSeconds { get; }

    /// <summary>Per-step transient-retry cap (slice decision).</summary>
    public int MaxStepRetries { get; }

    /// <summary>Maximum run wall-clock duration in seconds (slice decision).</summary>
    public int MaxExecutionDurationSeconds { get; }

    /// <summary>Fan-out default: false (one active run per mission) unless a grant allows more.</summary>
    public bool FanOutDefaultEnabled { get; }

    // ---- Dispatch ----

    /// <summary>
    /// Dispatches an authorized mission: validates the request, replays an
    /// idempotent dispatch, revalidates the grant through the dispatch
    /// gate (C1 via the seam + C3), enforces fan-out, derives the
    /// execution receipt, and creates the run + steps + queue item.
    /// A dispatch with an invalid grant moves the mission to BLOCKED (or
    /// AWAITING_APPROVAL when the spec changed) with the reason recorded.
    /// </summary>
    public async Task<(Run? Run, AuthorizationReceipt? Receipt, string? Error, string? ReasonCode, bool IsReplay)> DispatchAsync(
        Principal dispatcher,
        Guid missionId,
        Guid grantId,
        List<DispatchStep> steps,
        int priority,
        string idempotencyKey,
        CancellationToken cancellationToken)
    {
        if (missionId == Guid.Empty || grantId == Guid.Empty
            || string.IsNullOrWhiteSpace(idempotencyKey) || idempotencyKey.Length > 512)
        {
            return (null, null, "missionId, grantId, and a non-empty Idempotency-Key are required.", "invalid-request", false);
        }

        if (priority is < 1 or > 100)
        {
            return (null, null, "priority must be 1-100.", "invalid-request", false);
        }

        if (steps.Count > 100)
        {
            return (null, null, "at most 100 steps per dispatch.", "invalid-request", false);
        }

        foreach (var step in steps)
        {
            if (string.IsNullOrWhiteSpace(step.Name) || step.Name.Length > 256)
            {
                return (null, null, "each step needs a name of at most 256 characters.", "invalid-request", false);
            }

            if (step.Action is not ("log" or "digest" or "write"))
            {
                return (null, null, $"step '{step.Name}': action must be log, digest, or write.", "invalid-request", false);
            }

            if (string.IsNullOrWhiteSpace(step.Input) || step.Input.Length > 8000)
            {
                return (null, null, $"step '{step.Name}': input is required and at most 8000 characters.", "invalid-request", false);
            }
        }

        // Idempotency (R5-AC3): a replay with the same key returns the
        // EXISTING run — no second execution. A key used for a different
        // mission is a client error, not a replay.
        var existing = await _db.Runs
            .FirstOrDefaultAsync(r => r.IdempotencyKey == idempotencyKey, cancellationToken);
        if (existing is not null)
        {
            if (existing.MissionId != missionId)
            {
                return (null, null, "Idempotency-Key already used for a different mission.", "idempotency-key-mismatch", false);
            }

            var replayGrant = await _db.AuthorizationGrants.FindAsync([existing.GrantId], cancellationToken);
            var replayReceipt = replayGrant is null
                ? null
                : TryDeriveReceipt(replayGrant);
            return (existing, replayReceipt, null, null, true);
        }

        var mission = await _db.Missions.FindAsync([missionId], cancellationToken);
        if (mission is null || mission.TenantId != dispatcher.TenantId)
        {
            return (null, null, "mission-not-found", "mission-not-found", false);
        }

        var grant = await _db.AuthorizationGrants.FindAsync([grantId], cancellationToken);
        if (grant is null)
        {
            return (null, null, "grant-not-found", "grant-not-found", false);
        }

        if (grant.MissionId != missionId)
        {
            return (null, null, "grant-mission-mismatch", "grant-mission-mismatch", false);
        }

        // The dispatch gate (R4 defines it, R5 builds dispatch): C1 via
        // the seam + C3 against the mission's CURRENT spec. The caller
        // must be the grantee (the seam denies "not-grantee").
        var revalidation = await _govern.RevalidateGrantAsync(grantId, missionId, dispatcher, cancellationToken);
        if (revalidation is null)
        {
            return (null, null, "grant-not-found", "grant-not-found", false);
        }

        var (evaluation, c3Pass) = revalidation.Value;
        if (!evaluation.Allowed || !c3Pass)
        {
            var reasonCode = !evaluation.Allowed ? evaluation.ReasonCode : "c3-failed";
            await RecordAdmissionRefusalAsync(mission, grant, reasonCode, cancellationToken);
            return (null, null, $"grant-invalid: {reasonCode}", reasonCode, false);
        }

        if (!grant.Capabilities.Contains(ExecutionCapability))
        {
            return (null, null, $"grant does not include capability '{ExecutionCapability}'.", "capability-not-granted", false);
        }

        // Terminal missions never dispatch again (AC9: dispatch from a
        // terminal state is an invalid transition).
        if (mission.Status is MissionLifecycle.Completed or MissionLifecycle.Failed
            or MissionLifecycle.DeadLetter or MissionLifecycle.Cancelled or MissionLifecycle.Expired)
        {
            return (null, null, $"cannot dispatch from mission status {mission.Status}.", "invalid-transition", false);
        }

        // Fan-out (R5-AC7): one active run per mission by default. A grant
        // whose scope explicitly includes "mission.fanout:<n>" allows up
        // to n concurrent runs — never a UI toggle.
        var activeRuns = await _db.Runs
            .CountAsync(r => r.MissionId == missionId && ActiveRunStatuses.Contains(r.Status), cancellationToken);
        var fanOutLimit = ParseFanOutLimit(grant) ?? (FanOutDefaultEnabled ? int.MaxValue : 1);
        if (activeRuns >= fanOutLimit)
        {
            return (null, null, "fan-out-refused: a run is already active for this mission.", "fan-out-refused", false);
        }

        var receipt = _receipts.DeriveReceipt(grant, ExecutionCapability);
        var now = TruncateToMicroseconds(DateTime.UtcNow);
        var run = new Run
        {
            Id = Guid.NewGuid(),
            MissionId = missionId,
            GrantId = grantId,
            ReceiptId = grant.Id.ToString(),
            Status = MissionLifecycle.Queued,
            ExecutionKind = "LIVE",
            IdempotencyKey = idempotencyKey,
            Attempt = 1,
            StepIndex = 0,
            Priority = priority,
            WorkerId = null,
            ClaimLeaseExpiresAtUtc = null,
            FailureRecord = null,
            PartialOutputsJson = null,
            GateDecisionsJson = CanonicalJson.Stringify(new List<Dictionary<string, object?>>
            {
                new() { ["gate"] = "dispatch-c1", ["outcome"] = "ALLOW", ["reasonCode"] = evaluation.ReasonCode },
                new() { ["gate"] = "dispatch-c3", ["outcome"] = "ALLOW", ["reasonCode"] = "c3-pass" },
            }),
            C4SealPending = false,
            CreatedAtUtc = now,
            StartedAtUtc = null,
            CompletedAtUtc = null,
        };
        _db.Runs.Add(run);

        for (var i = 0; i < steps.Count; i++)
        {
            _db.RunSteps.Add(new RunStep
            {
                Id = Guid.NewGuid(),
                RunId = run.Id,
                StepIndex = i,
                Name = steps[i].Name.Trim(),
                Action = steps[i].Action,
                ActionInput = steps[i].Input,
                Status = "PENDING",
                LogDigest = null,
                ArtifactDigestsJson = null,
                StartedAtUtc = null,
                CompletedAtUtc = null,
                RetryCount = 0,
                FailureKind = null,
                FailureReason = null,
            });
        }

        var queuePosition = await _db.QueueItems.CountAsync(cancellationToken) + 1;
        _db.QueueItems.Add(new QueueItem
        {
            Id = Guid.NewGuid(),
            RunId = run.Id,
            MissionId = missionId,
            GrantId = grantId,
            Priority = priority,
            Eligibility = true,
            EligibilityReason = "grant-valid",
            Position = queuePosition,
            EnqueuedAtUtc = now,
        });

        // A fresh dispatch moves the mission to QUEUED. A fan-out dispatch
        // (an active run already exists) leaves the mission status
        // unchanged — the mission is already QUEUED/RUNNING.
        if (activeRuns == 0)
        {
            TransitionMission(mission, MissionLifecycle.Queued);
        }

        AppendOutbox(
            "MISSION_QUEUED",
            mission.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["missionId"] = mission.Id.ToString(),
                ["grantId"] = grant.Id.ToString(),
                ["runId"] = run.Id.ToString(),
                ["priority"] = priority,
                ["status"] = MissionLifecycle.Queued,
            }),
            correlationId: run.Id,
            causationId: grant.Id);
        AppendOutbox(
            "RUN_DISPATCHED",
            run.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["runId"] = run.Id.ToString(),
                ["missionId"] = mission.Id.ToString(),
                ["grantId"] = grant.Id.ToString(),
                ["receiptId"] = run.ReceiptId,
                ["executionKind"] = "LIVE",
                ["idempotencyKey"] = idempotencyKey,
                ["attempt"] = 1,
                ["stepCount"] = steps.Count,
            }),
            correlationId: run.Id,
            causationId: grant.Id);

        await _db.SaveChangesAsync(cancellationToken);
        return (run, receipt, null, null, false);
    }

    // ---- Hold / Resume / Abort ----

    /// <summary>
    /// HOLDs a RUNNING run with exact state (step index, partial outputs,
    /// receipts so far). The grant is revalidated at hold; a run whose
    /// grant died cannot be held (fail-closed) — abort is the escape
    /// hatch for that case.
    /// </summary>
    public async Task<(Run? Run, string? Error, string? ReasonCode)> HoldAsync(
        Principal principal,
        Guid runId,
        string? partialOutputs,
        CancellationToken cancellationToken)
    {
        var (run, mission, error, reasonCode) = await LoadRunForLifecycleAsync(principal, runId, cancellationToken);
        if (run is null)
        {
            return (null, error, reasonCode);
        }

        if (run.Status != MissionLifecycle.Running)
        {
            return (null, $"cannot hold a run in status {run.Status}.", "invalid-transition");
        }

        var revalidation = await _govern.RevalidateGrantAsync(run.GrantId, run.MissionId, principal, cancellationToken);
        if (revalidation is null || !revalidation.Value.Evaluation.Allowed || !revalidation.Value.C3Pass)
        {
            var code = revalidation is null ? "grant-not-found" : revalidation.Value.Evaluation.Allowed ? "c3-failed" : revalidation.Value.Evaluation.ReasonCode;
            return (null, $"grant-invalid: {code}", code);
        }

        run.Status = MissionLifecycle.Hold;
        run.PartialOutputsJson = partialOutputs;
        TransitionMission(mission!, MissionLifecycle.Hold);
        AppendOutbox(
            "RUN_HELD",
            run.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["runId"] = run.Id.ToString(),
                ["missionId"] = run.MissionId.ToString(),
                ["stepIndex"] = run.StepIndex,
                ["partialOutputsRecorded"] = partialOutputs is not null,
            }),
            correlationId: run.Id,
            causationId: null);
        await _db.SaveChangesAsync(cancellationToken);
        return (run, null, null);
    }

    /// <summary>
    /// Resumes a HOLD run (R5-AC5): with exact state intact. A revoked/
    /// expired grant blocks resume → the mission goes BLOCKED and the run
    /// stays HOLD. A live lease resumes to RUNNING (same worker); an
    /// expired lease resumes to QUEUED (re-claim).
    /// </summary>
    public async Task<(Run? Run, string? Error, string? ReasonCode)> ResumeAsync(
        Principal principal,
        Guid runId,
        CancellationToken cancellationToken)
    {
        var (run, mission, error, reasonCode) = await LoadRunForLifecycleAsync(principal, runId, cancellationToken);
        if (run is null)
        {
            return (null, error, reasonCode);
        }

        if (run.Status != MissionLifecycle.Hold)
        {
            return (null, $"cannot resume a run in status {run.Status}.", "invalid-transition");
        }

        var revalidation = await _govern.RevalidateGrantAsync(run.GrantId, run.MissionId, principal, cancellationToken);
        if (revalidation is null || !revalidation.Value.Evaluation.Allowed || !revalidation.Value.C3Pass)
        {
            var code = revalidation is null ? "grant-not-found" : revalidation.Value.Evaluation.Allowed ? "c3-failed" : revalidation.Value.Evaluation.ReasonCode;
            // AC5: a revoked/expired grant blocks resume → BLOCKED.
            TransitionMission(mission!, MissionLifecycle.Blocked);
            AppendOutbox(
                "MISSION_BLOCKED",
                mission!.Id.ToString(),
                CanonicalJson.Stringify(new Dictionary<string, object?>
                {
                    ["missionId"] = mission.Id.ToString(),
                    ["runId"] = run.Id.ToString(),
                    ["reason"] = code,
                    ["blockedAt"] = "resume",
                }),
                correlationId: run.Id,
                causationId: null);
            await _db.SaveChangesAsync(cancellationToken);
            return (null, $"grant-invalid: {code}", code);
        }

        var now = TruncateToMicroseconds(DateTime.UtcNow);
        if (run.WorkerId is not null
            && run.ClaimLeaseExpiresAtUtc is not null
            && run.ClaimLeaseExpiresAtUtc > now)
        {
            // Same worker, live lease: back to RUNNING with a renewed lease.
            run.Status = MissionLifecycle.Running;
            run.ClaimLeaseExpiresAtUtc = now.AddSeconds(ClaimLeaseSeconds);
            TransitionMission(mission!, MissionLifecycle.Running);
        }
        else
        {
            // Lease lapsed (worker gone): back to QUEUED for re-claim.
            run.Status = MissionLifecycle.Queued;
            run.WorkerId = null;
            run.ClaimLeaseExpiresAtUtc = null;
            TransitionMission(mission!, MissionLifecycle.Queued);
        }

        AppendOutbox(
            "RUN_RESUMED",
            run.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["runId"] = run.Id.ToString(),
                ["missionId"] = run.MissionId.ToString(),
                ["status"] = run.Status,
                ["stepIndex"] = run.StepIndex,
            }),
            correlationId: run.Id,
            causationId: null);
        await _db.SaveChangesAsync(cancellationToken);
        return (run, null, null);
    }

    /// <summary>
    /// Aborts a run (QUEUED/RUNNING/HOLD/RETRYING → CANCELLED). Abort is
    /// the fail-safe: it does NOT require a valid grant — a revoked or
    /// expired grant must never trap a run in HOLD forever. It requires
    /// an authenticated session in the mission's tenant, and the caller
    /// must be the grantee or hold the approver role. The acting
    /// principal is recorded in the outbox row and the ledger entry.
    /// </summary>
    public async Task<(Run? Run, string? Error, string? ReasonCode)> AbortAsync(
        Principal principal,
        Guid runId,
        string? reason,
        CancellationToken cancellationToken)
    {
        var (run, mission, error, reasonCode) = await LoadRunForLifecycleAsync(principal, runId, cancellationToken);
        if (run is null)
        {
            return (null, error, reasonCode);
        }

        if (run.Status is not (MissionLifecycle.Queued or MissionLifecycle.Running
            or MissionLifecycle.Hold or MissionLifecycle.Retrying))
        {
            return (null, $"cannot abort a run in status {run.Status}.", "invalid-transition");
        }

        var grant = await _db.AuthorizationGrants.FindAsync([run.GrantId], cancellationToken);
        var isGrantee = grant is not null && grant.GrantedTo == principal.Id;
        if (!isGrantee && !principal.Roles.Contains(MiniGovernService.ApproverRole))
        {
            return (null, "abort requires the grantee or an approver.", "not-authorized-to-abort");
        }

        var now = TruncateToMicroseconds(DateTime.UtcNow);
        run.Status = MissionLifecycle.Cancelled;
        run.CompletedAtUtc = now;
        run.FailureRecord = string.IsNullOrWhiteSpace(reason) ? "aborted" : reason.Trim();
        TransitionMission(mission!, MissionLifecycle.Cancelled);
        await MarkQueueItemAsync(run, eligible: false, "aborted", cancellationToken);

        AppendOutbox(
            "RUN_ABORTED",
            run.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["runId"] = run.Id.ToString(),
                ["missionId"] = run.MissionId.ToString(),
                ["abortedBy"] = principal.Id.ToString(),
                ["reason"] = run.FailureRecord,
            }),
            correlationId: run.Id,
            causationId: null);
        var ledgerPayload = CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["runId"] = run.Id.ToString(),
            ["missionId"] = run.MissionId.ToString(),
            ["status"] = MissionLifecycle.Cancelled,
            ["abortedBy"] = principal.Id.ToString(),
            ["reason"] = run.FailureRecord,
        });
        await AppendLedgerEntryAsync("RUN_CANCELLED", run.Id.ToString(), ledgerPayload, cancellationToken);

        await _db.SaveChangesAsync(cancellationToken);
        return (run, null, null);
    }

    // ---- Step reports (worker) ----

    /// <summary>
    /// The worker reports a step's completion (or failure) for the run it
    /// claimed. Enforcement, in order: the presented receipt must verify
    /// against the STORED grant (a client-supplied grant is refused,
    /// R5-AC15); the reporting worker must be the claiming worker; the
    /// run must be RUNNING or RETRYING; the claim lease must be live
    /// (a lapsed lease means the run may have been re-queued); the step
    /// index must be the run's current step. Every report extends the
    /// lease (the step report IS the heartbeat in R5 — there is no
    /// separate heartbeat endpoint among the scope's 8). A transient
    /// failure within the retry limit moves the run to RETRYING with a
    /// NEW idempotency key; at the limit (or on a permanent failure) the
    /// run dead-letters. Completing the last step completes the run
    /// (steps pass + receipts captured; the C4 conjunct is recorded
    /// NOT YET ENFORCED).
    /// </summary>
    public async Task<(Run? Run, string? Error, string? ReasonCode)> ReportStepAsync(
        Principal workerPrincipal,
        string workerId,
        Guid runId,
        StepReport report,
        AuthorizationReceipt receipt,
        CancellationToken cancellationToken)
    {
        var run = await _db.Runs.FindAsync([runId], cancellationToken);
        if (run is null)
        {
            return (null, "run-not-found", "run-not-found");
        }

        var mission = await _db.Missions.FindAsync([run.MissionId], cancellationToken);
        if (mission is null || mission.TenantId != workerPrincipal.TenantId)
        {
            return (null, "run-not-found", "run-not-found");
        }

        // The receipt must be for THIS run's grant, and it must verify
        // against the stored grant (never a client-supplied grant).
        if (receipt.Id.Value != run.GrantId.ToString() || !_receiptVerifier.IsVerified(receipt))
        {
            return (null, "receipt-unverified", "receipt-unverified");
        }

        if (run.WorkerId is null || run.WorkerId != workerId)
        {
            return (null, "worker-mismatch", "worker-mismatch");
        }

        if (run.Status is not (MissionLifecycle.Running or MissionLifecycle.Retrying))
        {
            return (null, $"cannot report a step for a run in status {run.Status}.", "invalid-transition");
        }

        var now = TruncateToMicroseconds(DateTime.UtcNow);
        if (run.ClaimLeaseExpiresAtUtc is null || run.ClaimLeaseExpiresAtUtc <= now)
        {
            return (null, "claim lease expired; re-claim the run.", "lease-expired");
        }

        if (run.StartedAtUtc is not null
            && (now - run.StartedAtUtc.Value).TotalSeconds > MaxExecutionDurationSeconds)
        {
            await DeadLetterAsync(run, mission, "max-execution-duration-exceeded", cancellationToken);
            await _db.SaveChangesAsync(cancellationToken);
            return (null, "max-execution-duration-exceeded", "max-execution-duration-exceeded");
        }

        if (report.StepIndex != run.StepIndex)
        {
            return (null, $"step-index-mismatch: run is at step {run.StepIndex}.", "step-index-mismatch");
        }

        var step = await _db.RunSteps
            .FirstOrDefaultAsync(s => s.RunId == runId && s.StepIndex == report.StepIndex, cancellationToken);
        if (step is null)
        {
            return (null, "step-not-found", "step-not-found");
        }

        if (step.Status == "COMPLETED")
        {
            return (null, "step-already-completed", "step-already-completed");
        }

        // A report on a RETRYING run begins the retry attempt: back to
        // RUNNING before the report is processed.
        if (run.Status == MissionLifecycle.Retrying)
        {
            run.Status = MissionLifecycle.Running;
            TransitionMission(mission, MissionLifecycle.Running);
        }

        // The lease is extended on every report (heartbeat).
        run.ClaimLeaseExpiresAtUtc = now.AddSeconds(ClaimLeaseSeconds);

        if (report.Status == "completed")
        {
            if (string.IsNullOrWhiteSpace(report.LogText))
            {
                return (null, "a completed step needs logText.", "invalid-request");
            }

            var artifactDigests = new List<Dictionary<string, object?>>();
            if (report.Artifacts is not null)
            {
                foreach (var artifact in report.Artifacts)
                {
                    if (string.IsNullOrWhiteSpace(artifact.Name) || artifact.Name.Length > 256)
                    {
                        return (null, "each artifact needs a name of at most 256 characters.", "invalid-request");
                    }

                    byte[] bytes;
                    try
                    {
                        bytes = Convert.FromBase64String(artifact.ContentBase64);
                    }
                    catch (FormatException)
                    {
                        return (null, $"artifact '{artifact.Name}': contentBase64 is not valid base64.", "invalid-artifact-encoding");
                    }

                    artifactDigests.Add(new Dictionary<string, object?>
                    {
                        ["name"] = artifact.Name,
                        ["sha256"] = RunReceiptService.ComputeArtifactDigest(bytes),
                    });
                }
            }

            step.Status = "COMPLETED";
            step.LogDigest = RunReceiptService.ComputeLogDigest(report.LogText);
            step.ArtifactDigestsJson = CanonicalJson.Stringify(artifactDigests);
            step.CompletedAtUtc = now;
            step.FailureKind = null;
            step.FailureReason = null;

            AppendOutbox(
                "RUN_STEP_COMPLETED",
                run.Id.ToString(),
                CanonicalJson.Stringify(new Dictionary<string, object?>
                {
                    ["runId"] = run.Id.ToString(),
                    ["stepIndex"] = step.StepIndex,
                    ["name"] = step.Name,
                    ["logDigest"] = step.LogDigest,
                    ["artifactDigests"] = artifactDigests,
                }),
                correlationId: run.Id,
                causationId: null);

            run.StepIndex++;
            var steps = await _db.RunSteps
                .Where(s => s.RunId == runId)
                .OrderBy(s => s.StepIndex)
                .ToListAsync(cancellationToken);
            if (run.StepIndex < steps.Count)
            {
                steps[run.StepIndex].StartedAtUtc = now;
            }
            else
            {
                // Last step completed: evaluate the completion gate. R6
                // ENFORCES the C4 conjunct (R5 recorded it NOT YET
                // ENFORCED): the completion transition calls the C4 check.
                // Without ALLOW the run does NOT complete — it stays
                // RUNNING with all steps done, C4SealPending true, and the
                // refusal recorded (reason + diagnostics on the run's gate
                // decisions and in a C4_COMPLETION_REFUSED outbox row). No
                // state is lost: the operator repairs the evidence and
                // re-requests the seal via POST /api/v2/runs/{id}/seal.
                var gate = RunReceiptService.EvaluateCompletionGate(run, steps);
                AppendGateDecision(run, new Dictionary<string, object?>
                {
                    ["gate"] = "completion",
                    ["outcome"] = gate.CanComplete ? "ALLOW" : "DENY",
                    ["stepsPass"] = gate.StepsPass,
                    ["receiptsCaptured"] = gate.ReceiptsCaptured,
                    ["c4Enforced"] = true,
                    ["c4Pending"] = true,
                    ["c4PendingReason"] = "C4 check runs now (R6); the seal request is pending until it ALLOWs.",
                });
                if (!gate.CanComplete)
                {
                    // Unreachable by construction (all steps COMPLETED with
                    // digests), but fail closed rather than completing.
                    await _db.SaveChangesAsync(cancellationToken);
                    return (null, "completion-gate-failed", "completion-gate-failed");
                }

                run.C4SealPending = true;
                var c4 = await _c4.EvaluateAsync(run.Id, cancellationToken);
                AppendGateDecision(run, new Dictionary<string, object?>
                {
                    ["gate"] = "c4",
                    ["outcome"] = c4.Outcome,
                    ["reasonCode"] = c4.ReasonCode,
                    ["evaluationId"] = c4.EvaluationId,
                    ["capsuleId"] = c4.CapsuleId?.ToString(),
                });
                if (c4.Outcome != "ALLOW")
                {
                    // C4 refusal semantics (R6 slice decision, recorded in
                    // the receipt): the run STAYS RUNNING. BLOCKED would
                    // conflate a repairable verification failure with an
                    // authorization failure (R5's meaning of BLOCKED) and
                    // would need a separate unblock path; RUNNING keeps
                    // the seal-retry path open without inventing a new
                    // status. The step report itself succeeded (200) —
                    // the run just did not complete.
                    run.C4SealPending = true;
                    AppendOutbox(
                        "C4_COMPLETION_REFUSED",
                        run.Id.ToString(),
                        CanonicalJson.Stringify(new Dictionary<string, object?>
                        {
                            ["runId"] = run.Id.ToString(),
                            ["missionId"] = run.MissionId.ToString(),
                            ["reasonCode"] = c4.ReasonCode,
                            ["evaluationId"] = c4.EvaluationId,
                            ["diagnostics"] = c4.Diagnostics.Select(d => new Dictionary<string, object?>
                            {
                                ["code"] = d.Code,
                                ["severity"] = d.Severity,
                                ["message"] = d.Message,
                                ["path"] = d.Path,
                            }).ToList(),
                        }),
                        correlationId: run.Id,
                        causationId: null);
                    await _db.SaveChangesAsync(cancellationToken);
                    return (run, null, null);
                }

                await CompleteSealedRunAsync(run, mission, steps, cancellationToken);
            }
        }
        else if (report.Status == "failed")
        {
            if (report.FailureKind is not ("transient" or "permanent"))
            {
                return (null, "failureKind must be transient or permanent.", "invalid-request");
            }

            step.Status = "FAILED";
            step.FailureKind = report.FailureKind;
            step.FailureReason = report.FailureReason;
            step.CompletedAtUtc = now;

            AppendOutbox(
                "RUN_FAILED",
                run.Id.ToString(),
                CanonicalJson.Stringify(new Dictionary<string, object?>
                {
                    ["runId"] = run.Id.ToString(),
                    ["stepIndex"] = step.StepIndex,
                    ["name"] = step.Name,
                    ["failureKind"] = report.FailureKind,
                    ["failureReason"] = report.FailureReason,
                    ["retryCount"] = step.RetryCount,
                }),
                correlationId: run.Id,
                causationId: null);

            if (report.FailureKind == "transient" && step.RetryCount < MaxStepRetries)
            {
                // Retry within the limit: RETRYING, then RUNNING on the
                // next report, with a NEW idempotency key (R5-AC4).
                step.RetryCount++;
                step.Status = "PENDING";
                step.StartedAtUtc = null;
                step.CompletedAtUtc = null;
                run.Attempt++;
                run.IdempotencyKey = $"idem_{run.MissionId}_{run.Attempt}";
                run.Status = MissionLifecycle.Retrying;
                TransitionMission(mission, MissionLifecycle.Retrying);
                AppendOutbox(
                    "RUN_RETRYING",
                    run.Id.ToString(),
                    CanonicalJson.Stringify(new Dictionary<string, object?>
                    {
                        ["runId"] = run.Id.ToString(),
                        ["stepIndex"] = step.StepIndex,
                        ["retryCount"] = step.RetryCount,
                        ["attempt"] = run.Attempt,
                        ["idempotencyKey"] = run.IdempotencyKey,
                    }),
                    correlationId: run.Id,
                    causationId: null);
            }
            else
            {
                var record = report.FailureKind == "transient"
                    ? $"retry-limit-reached: {report.FailureReason}"
                    : $"permanent-failure: {report.FailureReason}";
                await DeadLetterAsync(run, mission, record, cancellationToken);
            }
        }
        else
        {
            return (null, "step status must be completed or failed.", "invalid-request");
        }

        await _db.SaveChangesAsync(cancellationToken);
        return (run, null, null);
    }

    // ---- Lease sweep ----

    /// <summary>
    /// Lazy lease-expiry sweep (called by the claim path before picking a
    /// run): a RUNNING run whose claim lease expired returns to QUEUED
    /// for re-claim — a crashed worker never leaves a run stuck in
    /// RUNNING forever, and never allows two workers to execute the same
    /// run. Returns the number of runs re-queued.
    /// </summary>
    public async Task<int> SweepExpiredLeasesAsync(CancellationToken cancellationToken)
    {
        var now = TruncateToMicroseconds(DateTime.UtcNow);
        var expired = await _db.Runs
            .Where(r => r.Status == MissionLifecycle.Running
                && r.ClaimLeaseExpiresAtUtc != null
                && r.ClaimLeaseExpiresAtUtc <= now)
            .ToListAsync(cancellationToken);
        if (expired.Count == 0)
        {
            return 0;
        }

        foreach (var run in expired)
        {
            var mission = await _db.Missions.FindAsync([run.MissionId], cancellationToken);
            run.Status = MissionLifecycle.Queued;
            run.WorkerId = null;
            run.ClaimLeaseExpiresAtUtc = null;
            if (mission is not null)
            {
                TransitionMission(mission, MissionLifecycle.Queued);
            }

            AppendOutbox(
                "RUN_REQUEUED",
                run.Id.ToString(),
                CanonicalJson.Stringify(new Dictionary<string, object?>
                {
                    ["runId"] = run.Id.ToString(),
                    ["missionId"] = run.MissionId.ToString(),
                    ["reason"] = "claim-lease-expired",
                }),
                correlationId: run.Id,
                causationId: null);
        }

        await _db.SaveChangesAsync(cancellationToken);
        return expired.Count;
    }

    // ---- Helpers ----

    /// <summary>
    /// Loads a run + its mission for a lifecycle call, tenant-scoped.
    /// A run in another tenant reads as not found (no existence leak).
    /// </summary>
    internal async Task<(Run? Run, Mission? Mission, string? Error, string? ReasonCode)> LoadRunForLifecycleAsync(
        Principal principal,
        Guid runId,
        CancellationToken cancellationToken)
    {
        var run = await _db.Runs.FindAsync([runId], cancellationToken);
        if (run is null)
        {
            return (null, null, "run-not-found", "run-not-found");
        }

        var mission = await _db.Missions.FindAsync([run.MissionId], cancellationToken);
        if (mission is null || mission.TenantId != principal.TenantId)
        {
            return (null, null, "run-not-found", "run-not-found");
        }

        return (run, mission, null, null);
    }

    /// <summary>
    /// Applies a mission status change only when the §4 transition table
    /// allows it; an invalid transition is left unapplied (the caller
    /// refuses the operation). The transition table is the enforcement
    /// (R5-AC9); the caller records the refusal.
    /// </summary>
    internal static void TransitionMission(Mission mission, string to)
    {
        if (MissionLifecycle.IsValidTransition(mission.Status, to))
        {
            mission.Status = to;
            mission.UpdatedAtUtc = TruncateToMicroseconds(DateTime.UtcNow);
        }
    }

    /// <summary>
    /// Admission refusal (grant invalid at dispatch): the mission goes
    /// BLOCKED — or AWAITING_APPROVAL when the spec changed (the grant
    /// is void and the mission needs re-authorization) — with the reason
    /// recorded in the outbox row (R5-AC9 audit entry).
    /// </summary>
    private async Task RecordAdmissionRefusalAsync(
        Mission mission,
        AuthorizationGrant grant,
        string reasonCode,
        CancellationToken cancellationToken)
    {
        var specChanged = grant.SpecHash != mission.ComputeSpecHash()
            || grant.SpecVersion != mission.SpecVersion;
        TransitionMission(mission, specChanged ? MissionLifecycle.AwaitingApproval : MissionLifecycle.Blocked);
        AppendOutbox(
            "MISSION_BLOCKED",
            mission.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["missionId"] = mission.Id.ToString(),
                ["grantId"] = grant.Id.ToString(),
                ["reason"] = reasonCode,
                ["specChanged"] = specChanged,
                ["blockedAt"] = "dispatch",
            }),
            correlationId: mission.Id,
            causationId: grant.Id);
        await _db.SaveChangesAsync(cancellationToken);
    }

    /// <summary>
    /// Completes a run whose C4 check ALLOWed (R6): run + mission →
    /// COMPLETED, queue item ineligible, RUN_COMPLETED outbox row +
    /// terminal ledger entry. Called from the last-step report path and
    /// from the seal endpoint (a run sealed after a C4 refusal completes
    /// through the same transition). C4SealPending is already false —
    /// the seal cleared it on success.
    /// </summary>
    internal async Task CompleteSealedRunAsync(
        Run run,
        Mission mission,
        List<RunStep> steps,
        CancellationToken cancellationToken)
    {
        var now = TruncateToMicroseconds(DateTime.UtcNow);
        run.Status = MissionLifecycle.Completed;
        run.C4SealPending = false;
        run.CompletedAtUtc = now;
        TransitionMission(mission, MissionLifecycle.Completed);
        await MarkQueueItemAsync(run, eligible: false, "completed", cancellationToken);
        var terminalSet = RunReceiptService.BuildTerminalReceiptSet(run, steps, mission);
        AppendOutbox(
            "RUN_COMPLETED",
            run.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["runId"] = run.Id.ToString(),
                ["missionId"] = run.MissionId.ToString(),
                ["executionKind"] = "LIVE",
                ["terminalReceiptSet"] = JsonSerializer.Deserialize<JsonElement>(terminalSet),
            }),
            correlationId: run.Id,
            causationId: null);
        await AppendLedgerEntryAsync("RUN_COMPLETED", run.Id.ToString(), terminalSet, cancellationToken);
    }

    /// <summary>Marks the run's queue item ineligible with the reason (claim/abort/dead-letter/complete).</summary>
    internal async Task MarkQueueItemAsync(Run run, bool eligible, string reason, CancellationToken cancellationToken)
    {
        var item = await _db.QueueItems
            .FirstOrDefaultAsync(q => q.RunId == run.Id, cancellationToken);
        if (item is not null)
        {
            item.Eligibility = eligible;
            item.EligibilityReason = reason;
        }
    }

    /// <summary>
    /// Dead-letters a run (retry limit reached, permanent failure, or
    /// max-execution-duration exceeded): run + mission → DEAD_LETTER,
    /// queue item ineligible, outbox row + terminal ledger entry.
    /// </summary>
    private async Task DeadLetterAsync(Run run, Mission mission, string failureRecord, CancellationToken cancellationToken)
    {
        var now = TruncateToMicroseconds(DateTime.UtcNow);
        run.Status = MissionLifecycle.DeadLetter;
        run.FailureRecord = failureRecord;
        run.CompletedAtUtc = now;
        TransitionMission(mission, MissionLifecycle.DeadLetter);
        await MarkQueueItemAsync(run, eligible: false, "dead-lettered", cancellationToken);
        AppendOutbox(
            "RUN_DEAD_LETTERED",
            run.Id.ToString(),
            CanonicalJson.Stringify(new Dictionary<string, object?>
            {
                ["runId"] = run.Id.ToString(),
                ["missionId"] = run.MissionId.ToString(),
                ["failureRecord"] = failureRecord,
            }),
            correlationId: run.Id,
            causationId: null);
        var ledgerPayload = CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["runId"] = run.Id.ToString(),
            ["missionId"] = run.MissionId.ToString(),
            ["status"] = MissionLifecycle.DeadLetter,
            ["failureRecord"] = failureRecord,
        });
        await AppendLedgerEntryAsync("RUN_DEAD_LETTERED", run.Id.ToString(), ledgerPayload, cancellationToken);
    }

    /// <summary>Appends a gate decision to the run's gate-decisions JSON array.</summary>
    internal static void AppendGateDecision(Run run, Dictionary<string, object?> decision)
    {
        var existing = string.IsNullOrWhiteSpace(run.GateDecisionsJson)
            ? new List<Dictionary<string, object?>>()
            : JsonSerializer.Deserialize<List<Dictionary<string, object?>>>(run.GateDecisionsJson, JsonOptions)
                ?? new List<Dictionary<string, object?>>();
        existing.Add(decision);
        run.GateDecisionsJson = CanonicalJson.Stringify(existing);
    }

    /// <summary>Fan-out limit from the grant's scope ("mission.fanout:&lt;n&gt;"), if present.</summary>
    private static int? ParseFanOutLimit(AuthorizationGrant grant)
    {
        foreach (var capability in grant.Capabilities)
        {
            if (capability.StartsWith(FanOutCapabilityPrefix, StringComparison.Ordinal)
                && int.TryParse(capability[FanOutCapabilityPrefix.Length..], out var limit)
                && limit is >= 2 and <= 10)
            {
                return limit;
            }
        }

        return null;
    }

    /// <summary>Derives the execution receipt; null when the grant lacks the capability.</summary>
    private AuthorizationReceipt? TryDeriveReceipt(AuthorizationGrant grant)
    {
        try
        {
            return _receipts.DeriveReceipt(grant, ExecutionCapability);
        }
        catch (UnauthorizedExecutionException)
        {
            return null;
        }
    }

    internal void AppendOutbox(
        string eventType,
        string aggregateId,
        string canonicalPayload,
        Guid? correlationId,
        Guid? causationId)
    {
        _db.OutboxRows.Add(new OutboxRow
        {
            Id = Guid.NewGuid(),
            EventType = eventType,
            AggregateId = aggregateId,
            Payload = canonicalPayload,
            CorrelationId = correlationId,
            CausationId = causationId,
            CreatedAtUtc = TruncateToMicroseconds(DateTime.UtcNow),
            PublishedAtUtc = null,
        });
    }

    /// <summary>
    /// Hash-chained ledger append (R4's rule, reused): hash(i) =
    /// SHA256(hash(i-1) + canonicalPayload); genesis previous hash is 64
    /// zeros. R6 fix (revised 2026-11-25 after live evidence): entries
    /// added earlier in THIS transaction are not yet in the database, so
    /// the DB query alone would chain every entry in one transaction to
    /// the same previous hash (the seal + verify + complete sequence
    /// appends three entries in one transaction). The in-flight tail is
    /// the last ADDED entry in this transaction, ordered by CreatedAtUtc
    /// — the true append order. Two earlier forms were WRONG and are
    /// recorded so they are not reintroduced: (a)
    /// <c>Local.LastOrDefault()</c> — DbSet.Local does NOT guarantee
    /// insertion order (observed live: in the seal+verify+complete
    /// triple every entry chained to the pre-transaction tail);
    /// (b) max-Sequence as the DB tail — the database-assigned Sequence
    /// reflects EF's insert order at SaveChanges, not the order entries
    /// were added (observed live: two same-transaction entries swapped
    /// sequence order, so the next transaction's tail query picked the
    /// wrong predecessor). The DB fallback therefore orders by
    /// CreatedAtUtc, then Sequence as a tiebreak. (The cross-request
    /// race — two concurrent transactions reading the same DB tail — is
    /// pre-existing R5 behavior, unchanged here.)
    /// </summary>
    internal async Task AppendLedgerEntryAsync(
        string entryType,
        string aggregateId,
        string canonicalPayload,
        CancellationToken cancellationToken)
    {
        var localAdded = _db.LedgerEntries.Local
            .Where(e => _db.Entry(e).State == EntityState.Added)
            .OrderByDescending(e => e.CreatedAtUtc)
            .FirstOrDefault();
        string previousHash;
        if (localAdded is not null)
        {
            previousHash = localAdded.Hash;
        }
        else
        {
            var last = await _db.LedgerEntries
                .OrderByDescending(e => e.CreatedAtUtc)
                .ThenByDescending(e => e.Sequence)
                .FirstOrDefaultAsync(cancellationToken);
            previousHash = last?.Hash ?? new string('0', 64);
        }

        var hash = CanonicalJson.Sha256Hex(previousHash + canonicalPayload);
        _db.LedgerEntries.Add(new LedgerEntry
        {
            Id = Guid.NewGuid(),
            EntryType = entryType,
            AggregateId = aggregateId,
            CanonicalPayload = canonicalPayload,
            PreviousHash = previousHash,
            Hash = hash,
            CreatedAtUtc = TruncateToMicroseconds(DateTime.UtcNow),
        });
    }

    internal static DateTime TruncateToMicroseconds(DateTime value)
        => new(value.Ticks - (value.Ticks % 10), DateTimeKind.Utc);
}

/// <summary>One step of a dispatch plan.</summary>
public sealed record DispatchStep(string Name, string Action, string? Input);

/// <summary>One artifact input in a step report (base64 content bytes).</summary>
public sealed record StepArtifactInput(string Name, string ContentBase64);

/// <summary>A worker's step report: completion (with receipts) or failure (classified).</summary>
public sealed record StepReport(
    int StepIndex,
    string Status,
    string? LogText,
    List<StepArtifactInput>? Artifacts,
    string? FailureKind,
    string? FailureReason);
