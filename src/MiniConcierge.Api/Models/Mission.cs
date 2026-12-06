using MiniConcierge.Api.Services;

namespace MiniConcierge.Api.Models;

/// <summary>
/// A mission intake record. Minimal S1 shape: identity, objective, optional
/// scope / acceptance criteria, lifecycle status, audit timestamps, and the
/// idempotency key that made its creation safe to retry.
/// R4 adds §3.2 MissionIdentity columns (tenant_id, origin, principal_id)
/// and the spec binding (spec_version; spec hash computed from the current
/// spec fields — see <see cref="ComputeSpecHash"/>).
/// </summary>
public sealed class Mission
{
    public Guid Id { get; set; }

    public required string Objective { get; set; }

    public string? Scope { get; set; }

    public string? AcceptanceCriteria { get; set; }

    /// <summary>S1 only ever stores "Created" — no state machine yet.</summary>
    public required string Status { get; set; }

    public DateTime CreatedAtUtc { get; set; }

    public DateTime UpdatedAtUtc { get; set; }

    /// <summary>Value of the Idempotency-Key header, if one was supplied.</summary>
    public string? IdempotencyKey { get; set; }

    /// <summary>
    /// R4 §3.2: tenant the mission belongs to. Nullable for pre-R4 rows;
    /// required for rows created under R4 (set from the session principal).
    /// </summary>
    public string? TenantId { get; set; }

    /// <summary>
    /// R4 §3.2: origin of the mission, recorded from the session principal
    /// ("principal:&lt;guid&gt;"). Nullable for pre-R4 rows.
    /// </summary>
    public string? Origin { get; set; }

    /// <summary>
    /// R4 §3.2: principal who created the mission. Nullable for pre-R4 rows.
    /// </summary>
    public Guid? PrincipalId { get; set; }

    /// <summary>
    /// R4 §3.4/AC7/AC10: spec version the mission is currently on ("v1").
    /// A spec change moves this to a new version and voids grants bound to
    /// the old version (checked by the C3 seam against
    /// <see cref="ComputeSpecHash()"/>).
    /// </summary>
    public required string SpecVersion { get; set; } = "v1";

    /// <summary>
    /// Canonical spec hash of the mission's CURRENT spec fields. Computed on
    /// the fly (never stored) so a spec change is visible immediately: the
    /// stored grant's <c>specHash</c> is compared against this value by the
    /// C3 seam. Null fields canonicalize as JSON null.
    /// </summary>
    public string ComputeSpecHash() => ComputeSpecHash(Objective, Scope, AcceptanceCriteria);

    public static string ComputeSpecHash(string? objective, string? scope, string? acceptanceCriteria)
    {
        var canonical = CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["objective"] = objective,
            ["scope"] = scope,
            ["acceptanceCriteria"] = acceptanceCriteria,
        });
        return CanonicalJson.Sha256Hex(canonical);
    }
}

/// <summary>
/// R5 §4 mission lifecycle: the status state machine. S1/R4 left
/// <see cref="Mission.Status"/> as "Created"; R5 implements these
/// transitions on the mission record. The status values are exactly §4's;
/// no SEALED mission status is added (sealing is a capsule/evidence
/// transition, not a mission status). AUTHORIZED is the grant-verified
/// admission state: it is entered and left inside the dispatch
/// transaction (the stored row moves Created → QUEUED); the grant's
/// existence is the AUTHORIZED evidence. FAILED is in the §4 vocabulary
/// but is NOT produced by R5 (a failed step moves the run to RETRYING or
/// DEAD_LETTER). EXPIRED is not produced by R5 (no expiry timer in this
/// slice). A transition not in this table is refused with a reason and
/// an audit entry (R5-AC9).
/// </summary>
public static class MissionLifecycle
{
    public const string Created = "Created";
    public const string Intake = "INTAKE";
    public const string Proposal = "PROPOSAL";
    public const string Validating = "VALIDATING";
    public const string AwaitingApproval = "AWAITING_APPROVAL";
    public const string Authorized = "AUTHORIZED";
    public const string Queued = "QUEUED";
    public const string Running = "RUNNING";
    public const string Completed = "COMPLETED";
    public const string Failed = "FAILED";
    public const string Blocked = "BLOCKED";
    public const string Expired = "EXPIRED";
    public const string Cancelled = "CANCELLED";
    public const string Hold = "HOLD";
    public const string Retrying = "RETRYING";
    public const string DeadLetter = "DEAD_LETTER";

    private static readonly Dictionary<string, HashSet<string>> Allowed = new()
    {
        [Created] = new() { Queued, Blocked, AwaitingApproval },
        [AwaitingApproval] = new() { Queued, Blocked },
        [Authorized] = new() { Queued, Blocked },
        [Queued] = new() { Running, Cancelled, Blocked },
        // RUNNING → QUEUED is the lease-expiry re-queue (a crashed
        // worker's run returns to QUEUED for re-claim) — the only
        // re-queue path; it is not a dispatch.
        [Running] = new() { Hold, Retrying, Queued, Completed, DeadLetter, Cancelled, Blocked },
        [Hold] = new() { Running, Queued, Cancelled, Blocked },
        [Retrying] = new() { Running, Queued, DeadLetter, Cancelled, Blocked },
        [Blocked] = new() { Queued, AwaitingApproval },
        [Completed] = new(),
        [Failed] = new(),
        [DeadLetter] = new(),
        [Cancelled] = new(),
        [Expired] = new(),
        [Intake] = new() { Proposal, Cancelled },
        [Proposal] = new() { Validating, Cancelled },
        [Validating] = new() { AwaitingApproval, Cancelled },
    };

    /// <summary>True iff the §4 transition table allows from → to.</summary>
    public static bool IsValidTransition(string from, string to) =>
        Allowed.TryGetValue(from, out var allowed) && allowed.Contains(to);
}

/// <summary>POST /missions request body.</summary>
public sealed record CreateMissionRequest(
    string? Objective,
    string? Scope,
    string? AcceptanceCriteria)
{
    /// <summary>Returns null when valid, else a human-readable error.</summary>
    public string? Validate()
    {
        if (string.IsNullOrWhiteSpace(Objective))
        {
            return "objective is required and must not be blank.";
        }

        if (Objective!.Length > 2000)
        {
            return "objective must be at most 2000 characters.";
        }

        if (Scope is { Length: > 8000 })
        {
            return "scope must be at most 8000 characters.";
        }

        if (AcceptanceCriteria is { Length: > 8000 })
        {
            return "acceptanceCriteria must be at most 8000 characters.";
        }

        return null;
    }
}

/// <summary>
/// GET /missions response body. R4 adds the §3.2 identity fields and the
/// spec binding (AC10: the cockpit-facing read shows the spec version
/// alongside the mission).
/// </summary>
public sealed record MissionResponse(
    Guid Id,
    string Objective,
    string? Scope,
    string? AcceptanceCriteria,
    string Status,
    DateTime CreatedAtUtc,
    DateTime UpdatedAtUtc,
    string? TenantId,
    string? Origin,
    Guid? PrincipalId,
    string SpecVersion,
    string SpecHash,
    List<MissionRunLink> Runs)
{
    /// <summary>A mission with no run links loaded (create path — a fresh mission has no runs).</summary>
    public static MissionResponse From(Mission mission) => From(mission, []);

    /// <summary>
    /// R6: <paramref name="latestCapsuleIds"/> maps run id → latest
    /// capsule id (by sealed time); a run with no capsule maps to null.
    /// </summary>
    public static MissionResponse From(
        Mission mission,
        List<Run> runs,
        Dictionary<Guid, Guid>? latestCapsuleIds = null) => new(
        mission.Id,
        mission.Objective,
        mission.Scope,
        mission.AcceptanceCriteria,
        mission.Status,
        mission.CreatedAtUtc,
        mission.UpdatedAtUtc,
        mission.TenantId,
        mission.Origin,
        mission.PrincipalId,
        mission.SpecVersion,
        mission.ComputeSpecHash(),
        runs.Select(r => MissionRunLink.From(
            r,
            latestCapsuleIds is not null && latestCapsuleIds.TryGetValue(r.Id, out var capsuleId)
                ? capsuleId
                : null)).ToList());
}

/// <summary>
/// One run link on a mission read (R5 §5.1: mission reads include run
/// links — gate decisions + grant + run + capsule links). The link carries
/// the run's id, status, execution kind, grant id, and C4 seal-pending
/// state; the gate decisions themselves are on the run read
/// (<c>GET /api/v2/runs/{id}</c>), and the capsule is R6's — the link's
/// <c>CapsuleId</c> is the latest capsule for the run (null while
/// unsealed), and the terminal receipt set is the RUN_COMPLETED ledger
/// entry for the run id.
/// </summary>
public sealed record MissionRunLink(
    Guid RunId,
    string Status,
    string ExecutionKind,
    Guid GrantId,
    bool C4SealPending,
    int StepIndex,
    DateTime CreatedAtUtc,
    Guid? CapsuleId = null)
{
    public static MissionRunLink From(Run run, Guid? capsuleId = null) => new(
        run.Id,
        run.Status,
        run.ExecutionKind,
        run.GrantId,
        run.C4SealPending,
        run.StepIndex,
        run.CreatedAtUtc,
        capsuleId);
}
