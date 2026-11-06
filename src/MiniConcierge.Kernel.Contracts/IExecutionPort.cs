// Kernel execution port — §12 of adapter-architecture-PROPOSAL-2026-10-08.
// Pipeline reference (names only; the kernel owns the semantics):
//   MissionSlice → ExecutionPlan → AuthorizationRequest → miniGovern
//       → AuthorizationReceipt → AuthorizedExecutionRequest → adapter → miniCube
// The port accepts ONLY AuthorizedExecutionRequest. A bare ExecutionRequest
// is not a valid argument at the type level: the adapter cannot submit
// arbitrary work and cannot manufacture authorization (§8, §11, §45).

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// The kernel-owned execution port. Implemented by execution adapters
/// (e.g. the miniCube ExecutionAdapter vertical, slice (i)).
/// </summary>
public interface IExecutionPort
{
    /// <summary>
    /// Submits an authorized execution request to the runtime.
    /// The adapter verifies the authorization receipt; it never creates one.
    /// </summary>
    ValueTask<ExecutionSubmission> SubmitAsync(
        AuthorizedExecutionRequest request,
        CancellationToken cancellationToken);
}
