// The adapter's return contract — §12: IExecutionPort.SubmitAsync returns
// ValueTask<ExecutionSubmission>. Carries identity and idempotency evidence,
// never the execution result itself (results travel via miniEvidence).

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// Evidence that an authorized request was accepted for execution.
/// </summary>
public sealed record ExecutionSubmission(
    SubmissionId Id,
    AuthorizationId AuthorizationId,
    IdempotencyKey IdempotencyKey,
    DateTimeOffset SubmittedAt);
