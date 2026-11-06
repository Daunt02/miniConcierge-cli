// The bare (unauthorized) execution request.
// Per §12, this type MUST NOT be submittable to IExecutionPort directly:
// it becomes submittable only after miniGovern issues an AuthorizationReceipt
// and the AuthorizedExecutionRequest factory binds the two.

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// What should happen, before authorization. Carries no authority.
/// </summary>
public sealed record ExecutionRequest(
    MissionId MissionId,
    MissionSliceId SliceId,
    CapabilityId Capability,
    IReadOnlyDictionary<string, string> Parameters,
    CorrelationId? CorrelationId = null);
