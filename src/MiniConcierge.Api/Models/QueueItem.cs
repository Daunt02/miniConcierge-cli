namespace MiniConcierge.Api.Models;

/// <summary>
/// R5 admission record: one mission's entry in the queue. The mission
/// <c>status</c> is the lifecycle source of truth; the queue item is the
/// admission record that mirrors it. A mission whose dependency is not
/// COMPLETED is not eligible (dependency edges recorded — cross-mission
/// DAG orchestration beyond eligibility is out of scope).
/// </summary>
public sealed class QueueItem
{
    /// <summary>Queue id.</summary>
    public Guid Id { get; set; }

    /// <summary>
    /// The run this admission record belongs to. One queue item per run
    /// (a fan-out dispatch creates a second item for the same mission);
    /// the link is what lets abort/claim/dead-letter update exactly the
    /// right admission record.
    /// </summary>
    public Guid RunId { get; set; }

    public Guid MissionId { get; set; }

    public Guid GrantId { get; set; }

    /// <summary>1–100, from the mission's dispatch priority.</summary>
    public int Priority { get; set; }

    /// <summary>Eligible for claim (true) or not (false, with the reason).</summary>
    public bool Eligibility { get; set; }

    /// <summary>
    /// Eligible + reason, or ineligible + reason — the cockpit displays
    /// the reason; it does not reorder the queue.
    /// </summary>
    public required string EligibilityReason { get; set; }

    /// <summary>
    /// Rank at enqueue time (snapshot, 1-based). The GET /queue/items
    /// response recomputes live positions from the ordering (priority
    /// DESC, enqueued ASC); the stored value is the enqueue snapshot.
    /// </summary>
    public int Position { get; set; }

    public DateTime EnqueuedAtUtc { get; set; }
}

/// <summary>One item in the GET /api/v2/queue/items response.</summary>
public sealed record QueueItemResponse(
    Guid QueueId,
    Guid MissionId,
    Guid GrantId,
    int Priority,
    bool Eligibility,
    string EligibilityReason,
    int Position,
    DateTime EnqueuedAtUtc,
    string RunStatus)
{
    public static QueueItemResponse From(QueueItem item, int livePosition, string runStatus) => new(
        item.Id,
        item.MissionId,
        item.GrantId,
        item.Priority,
        item.Eligibility,
        item.EligibilityReason,
        livePosition,
        item.EnqueuedAtUtc,
        runStatus);
}
