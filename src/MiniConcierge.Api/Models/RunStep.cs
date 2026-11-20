namespace MiniConcierge.Api.Models;

/// <summary>
/// R5 step record: one step of a run's dispatch-time step plan. Steps are
/// created PENDING at dispatch from the plan; the claiming worker reports
/// each step's completion with receipts. The log digest is SHA-256 over
/// the step's log BYTES (computed by the API over the log text it
/// received — never over a constant string); artifact digests are SHA-256
/// over the artifact bytes the API received. A receipt without bytes
/// behind its digests is an error, not a record (R5 scope, Run receipts).
/// </summary>
public sealed class RunStep
{
    public Guid Id { get; set; }

    public Guid RunId { get; set; }

    public int StepIndex { get; set; }

    /// <summary>Step name from the dispatch plan.</summary>
    public required string Name { get; set; }

    /// <summary>
    /// The step's declared action, from the closed R5 set: "log" (record
    /// the declared message as the step log), "digest" (compute SHA-256
    /// over the declared input), "write" (write the declared content to
    /// a file under the worker's artifact directory). The worker performs
    /// exactly the declared action; domain task execution (agents, tools,
    /// commands) is a future slice on top of this runtime.
    /// </summary>
    public required string Action { get; set; }

    /// <summary>
    /// The declared action input: the log message (log), the input string
    /// to hash (digest), or the file content to write (write).
    /// </summary>
    public string? ActionInput { get; set; }

    /// <summary>PENDING | RUNNING | COMPLETED | FAILED.</summary>
    public required string Status { get; set; }

    /// <summary>SHA-256 hex over the step's log bytes (null until completed).</summary>
    public string? LogDigest { get; set; }

    /// <summary>
    /// JSON array of {"name", "sha256"} for the step's artifacts
    /// (null until completed).
    /// </summary>
    public string? ArtifactDigestsJson { get; set; }

    public DateTime? StartedAtUtc { get; set; }

    public DateTime? CompletedAtUtc { get; set; }

    /// <summary>Retries consumed by this step (transient failures only).</summary>
    public int RetryCount { get; set; }

    /// <summary>
    /// Worker-declared failure classification: "transient" | "permanent".
    /// The worker observed the failure; the retry/dead-letter policy is
    /// the API's (transient → RETRYING within the limit, else
    /// DEAD_LETTER; permanent → DEAD_LETTER directly).
    /// </summary>
    public string? FailureKind { get; set; }

    public string? FailureReason { get; set; }
}
