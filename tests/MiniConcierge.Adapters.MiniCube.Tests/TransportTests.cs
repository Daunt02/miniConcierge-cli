// Transport behavior: argument formation, timeout mapping, no internal retry.
// The stub runner replaces process spawning; no test contacts the real
// supervisor.

using Xunit;

namespace MiniConcierge.Adapters.MiniCube.Tests;

internal sealed class StubProcessRunner : IProcessRunner
{
    private readonly Func<string, IReadOnlyList<string>, ProcessResult> _run;

    public StubProcessRunner(Func<string, IReadOnlyList<string>, ProcessResult> run)
    {
        _run = run;
    }

    public string? LastExecutable { get; private set; }

    public IReadOnlyList<string>? LastArguments { get; private set; }

    public string? CapturedFileContent { get; private set; }

    public int Invocations { get; private set; }

    public Task<ProcessResult> RunAsync(
        string executable,
        IReadOnlyList<string> arguments,
        TimeSpan timeout,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        Invocations++;
        LastExecutable = executable;
        LastArguments = arguments;
        // arguments: [cubed.py, "admit", <tempfile>]
        if (arguments.Count == 3 && File.Exists(arguments[2]))
        {
            CapturedFileContent = File.ReadAllText(arguments[2]);
        }

        return Task.FromResult(_run(executable, arguments));
    }
}

public sealed class TransportTests
{
    private const string AllowStdout =
        "workload: w 1.0.0\ndecision: ALLOW d-7\nreason:   ok\n";

    [Fact]
    public async Task Admit_FormatsArguments_AndSendsEnvelope()
    {
        var runner = new StubProcessRunner((_, _) =>
            new ProcessResult(0, AllowStdout, string.Empty, TimedOut: false));
        var transport = new LocalProcessCubedTransport(
            "/cube/cubed.py", "python3", TimeSpan.FromSeconds(60), runner);

        const string envelope = """{"workload":"w"}""";
        var result = await transport.AdmitAsync(envelope, CancellationToken.None);

        Assert.Equal(1, runner.Invocations);
        Assert.Equal("python3", runner.LastExecutable);
        Assert.NotNull(runner.LastArguments);
        Assert.Equal(3, runner.LastArguments.Count);
        Assert.Equal("/cube/cubed.py", runner.LastArguments[0]);
        Assert.Equal("admit", runner.LastArguments[1]);
        Assert.EndsWith(".json", runner.LastArguments[2]);
        Assert.Equal(envelope, runner.CapturedFileContent);
        Assert.Equal(CubedDecisionOutcome.Allow, result.Outcome);
        Assert.Equal("d-7", result.DecisionId);
    }

    [Fact]
    public async Task Timeout_MapsToRefused()
    {
        var runner = new StubProcessRunner((_, _) =>
            new ProcessResult(-1, string.Empty, string.Empty, TimedOut: true));
        var transport = new LocalProcessCubedTransport(
            "/cube/cubed.py", "python3", TimeSpan.FromSeconds(1), runner);

        var result = await transport.AdmitAsync("{}", CancellationToken.None);

        Assert.Equal(CubedDecisionOutcome.Refused, result.Outcome);
        Assert.Contains("timed out", result.Reasons[0]);
    }

    [Fact]
    public async Task Transport_DoesNotRetry_FailingRunnerPropagatesOnce()
    {
        var runner = new StubProcessRunner((_, _) =>
            throw new InvalidOperationException("boom"));
        var transport = new LocalProcessCubedTransport(
            "/cube/cubed.py", "python3", TimeSpan.FromSeconds(60), runner);

        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            transport.AdmitAsync("{}", CancellationToken.None));

        Assert.Equal(1, runner.Invocations);
    }
}
