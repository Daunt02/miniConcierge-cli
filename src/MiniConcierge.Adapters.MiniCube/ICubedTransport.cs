// Transport seam (§13: transport-swappable). The adapter depends only on
// this interface; the local-process transport is one implementation.
// Tests substitute a stub — no test ever invokes the real supervisor.

namespace MiniConcierge.Adapters.MiniCube;

/// <summary>
/// Submits a cubed workload envelope and returns the parsed govern() outcome.
/// </summary>
public interface ICubedTransport
{
    Task<CubedAdmitResult> AdmitAsync(
        string workloadJson,
        CancellationToken cancellationToken);
}
