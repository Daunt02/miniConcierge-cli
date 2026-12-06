namespace MiniConcierge.Api.Models;

/// <summary>
/// R5 §4 run record: one execution of an authorized mission by a worker.
/// The run is the durable unit of execution — the mission record is the
/// lifecycle source of truth, the run is the execution of one attempt of
/// it. A run is created by dispatch (QUEUED), claimed by exactly one
/// worker (RUNNING), and ends in COMPLETED, DEAD_LETTER, or CANCELLED.
/// <c>ExecutionKind</c> is always "LIVE" for a worker-produced run — it is
/// set by the API, never accepted from a client (R5-AC8). The C4
/// completion-gate conjunct is ENFORCED by R6: the completion transition
/// calls the C4 check (seal + verification path) and refuses completion
/// without ALLOW (see <see cref="C4SealPending"/>).
/// </summary>
public sealed class Run
{
    /// <summary>Server-issued run id.</summary>
    public Guid Id { get; set; }

    public Guid MissionId { get; set; }

    /// <summary>The grant authorizing this run.</summary>
    public Guid GrantId { get; set; }

    /// <summary>
    /// The derived execution receipt's id (== the grant id — the receipt
    /// derives from the stored grant, see AuthorizationReceiptService).
    /// Null until dispatch derives the receipt.
    /// </summary>
    public string? ReceiptId { get; set; }

    /// <summary>
    /// QUEUED | RUNNING | HOLD | RETRYING | DEAD_LETTER | COMPLETED |
    /// FAILED | CANCELLED. FAILED is in the §4 vocabulary but is NOT
    /// produced by R5: a failed step moves the run to RETRYING or
    /// DEAD_LETTER (see MiniQueueService); the step failure itself is
    /// recorded on the RunStep.
    /// </summary>
    public required string Status { get; set; }

    /// <summary>
    /// Always "LIVE" for a worker-produced run (R5-AC8). The SIMULATED
    /// kind exists only in the React cockpit's labeled simulation mode
    /// and is never produced by this API.
    /// </summary>
    public required string ExecutionKind { get; set; } = "LIVE";

    /// <summary>
    /// <c>idem_&lt;missionId&gt;_&lt;attempt&gt;</c>, unique per attempt. A
    /// retry uses a NEW key; a dispatch replaying an old key returns the
    /// existing run (R5-AC3).
    /// </summary>
    public required string IdempotencyKey { get; set; }

    /// <summary>Increments per attempt; a retry uses a NEW idempotency key.</summary>
    public int Attempt { get; set; }

    /// <summary>Current step index; part of HOLD's exact state.</summary>
    public int StepIndex { get; set; }

    /// <summary>1–100, from the mission's dispatch priority.</summary>
    public int Priority { get; set; }

    /// <summary>The claiming worker's id; null until claimed.</summary>
    public string? WorkerId { get; set; }

    /// <summary>Claim lease expiry; null until claimed (see RunClaimService).</summary>
    public DateTime? ClaimLeaseExpiresAtUtc { get; set; }

    /// <summary>Reason + diagnostics for DEAD_LETTER (null otherwise).</summary>
    public string? FailureRecord { get; set; }

    /// <summary>
    /// HOLD exact state: the partial outputs recorded at HOLD (JSON).
    /// The step index is <see cref="StepIndex"/>; the receipts so far are
    /// the completed RunStep rows.
    /// </summary>
    public string? PartialOutputsJson { get; set; }

    /// <summary>
    /// Gate decisions recorded on the run (JSON): the dispatch-gate ALLOW
    /// (+ reason) and the claim-time C3 pass. The terminal receipt set's
    /// gate-decisions digest is computed over this (R6's capsule input).
    /// </summary>
    public string? GateDecisionsJson { get; set; }

    /// <summary>
    /// True on a COMPLETED run in R5, and on a RUNNING run whose steps
    /// are done but whose C4 check DENY'd in R6: the C4 seal was
    /// requested and is pending (R6 owns the verification path). R6
    /// clears it only on seal success. C4 refusal semantics (R6 slice
    /// decision, recorded in the R6 receipt): on a C4 DENY the run STAYS
    /// RUNNING (all steps complete), the reason + diagnostics are
    /// recorded on the run's gate decisions and in a C4_COMPLETION_REFUSED
    /// outbox row, C4SealPending stays true, and no state is lost — the
    /// operator repairs the evidence and re-requests the seal via
    /// POST /api/v2/runs/{id}/seal. BLOCKED was not chosen: it would
    /// conflate a repairable verification failure with an authorization
    /// failure (R5's meaning of BLOCKED) and would need a separate
    /// unblock path; RUNNING keeps the seal-retry path open without
    /// inventing a new status. A RUNNING run with all steps complete
    /// cannot accept further step reports (step-not-found) and is subject
    /// to the claim-lease sweep (re-queued on lease expiry) — the seal
    /// endpoint accepts RUNNING, QUEUED, and COMPLETED-with-pending runs.
    /// </summary>
    public bool C4SealPending { get; set; }

    public DateTime CreatedAtUtc { get; set; }

    public DateTime? StartedAtUtc { get; set; }

    public DateTime? CompletedAtUtc { get; set; }
}

/// <summary>GET /api/v2/runs/{id} response body. GateDecisionsJson is exposed: the mission read links to the run, and the run read carries its gate decisions (the §5.1 "gate decisions" link).</summary>
public sealed record RunResponse(
    Guid Id,
    Guid MissionId,
    Guid GrantId,
    string? ReceiptId,
    string Status,
    string ExecutionKind,
    string IdempotencyKey,
    int Attempt,
    int StepIndex,
    int Priority,
    string? WorkerId,
    DateTime? ClaimLeaseExpiresAtUtc,
    string? FailureRecord,
    string? PartialOutputsJson,
    string? GateDecisionsJson,
    bool C4SealPending,
    DateTime CreatedAtUtc,
    DateTime? StartedAtUtc,
    DateTime? CompletedAtUtc,
    List<RunStepResponse> Steps)
{
    public static RunResponse From(Run run, List<RunStep> steps) => new(
        run.Id,
        run.MissionId,
        run.GrantId,
        run.ReceiptId,
        run.Status,
        run.ExecutionKind,
        run.IdempotencyKey,
        run.Attempt,
        run.StepIndex,
        run.Priority,
        run.WorkerId,
        run.ClaimLeaseExpiresAtUtc,
        run.FailureRecord,
        run.PartialOutputsJson,
        run.GateDecisionsJson,
        run.C4SealPending,
        run.CreatedAtUtc,
        run.StartedAtUtc,
        run.CompletedAtUtc,
        steps.Select(RunStepResponse.From).ToList());
}

/// <summary>One step inside a RunResponse. ActionInput is included: the worker needs the declared input to execute the step.</summary>
public sealed record RunStepResponse(
    Guid Id,
    int StepIndex,
    string Name,
    string Action,
    string? ActionInput,
    string Status,
    string? LogDigest,
    string? ArtifactDigestsJson,
    DateTime? StartedAtUtc,
    DateTime? CompletedAtUtc,
    int RetryCount,
    string? FailureKind,
    string? FailureReason)
{
    public static RunStepResponse From(RunStep step) => new(
        step.Id,
        step.StepIndex,
        step.Name,
        step.Action,
        step.ActionInput,
        step.Status,
        step.LogDigest,
        step.ArtifactDigestsJson,
        step.StartedAtUtc,
        step.CompletedAtUtc,
        step.RetryCount,
        step.FailureKind,
        step.FailureReason);
}
