// §13 "local process" transport: invokes `cubed.py admit` with a workload
// envelope written to a temp file, then parses the govern() outcome.
// IMPORTANT: invoking this transport performs a REAL submission to the cubed
// supervisor (admission). It is implemented as part of the vertical but is
// NEVER invoked in tests; tests substitute a stub ICubedTransport. Live
// invocation requires separate authorization.

namespace MiniConcierge.Adapters.MiniCube;

/// <summary>
/// Submits workload envelopes to the cubed supervisor via local process
/// invocation of `cubed.py admit`.
/// </summary>
public sealed class LocalProcessCubedTransport : ICubedTransport
{
    private readonly IProcessRunner _runner;
    private readonly string _pythonExecutable;
    private readonly string _cubedScriptPath;
    private readonly TimeSpan _timeout;

    public LocalProcessCubedTransport(
        string cubedScriptPath,
        string pythonExecutable = "python3",
        TimeSpan? timeout = null,
        IProcessRunner? runner = null)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(cubedScriptPath);
        ArgumentException.ThrowIfNullOrWhiteSpace(pythonExecutable);
        _cubedScriptPath = cubedScriptPath;
        _pythonExecutable = pythonExecutable;
        _timeout = timeout ?? TimeSpan.FromSeconds(60);
        _runner = runner ?? new ProcessRunner();
    }

    public string CubedScriptPath => _cubedScriptPath;

    public TimeSpan Timeout => _timeout;

    public async Task<CubedAdmitResult> AdmitAsync(
        string workloadJson,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(workloadJson);

        var tempPath = Path.Combine(
            Path.GetTempPath(), $"cubed-workload-{Guid.NewGuid():N}.json");
        try
        {
            await File.WriteAllTextAsync(tempPath, workloadJson, cancellationToken)
                .ConfigureAwait(false);

            var result = await _runner.RunAsync(
                    _pythonExecutable,
                    new[] { _cubedScriptPath, "admit", tempPath },
                    _timeout,
                    cancellationToken)
                .ConfigureAwait(false);

            if (result.TimedOut)
            {
                return new CubedAdmitResult(
                    CubedDecisionOutcome.Refused,
                    null,
                    new[] { $"cubed admit timed out after {_timeout.TotalSeconds}s" },
                    result.StandardOutput,
                    result.ExitCode);
            }

            return CubedOutputParser.Parse(result.ExitCode, result.StandardOutput);
        }
        finally
        {
            try { File.Delete(tempPath); } catch { /* best effort */ }
        }
    }
}
