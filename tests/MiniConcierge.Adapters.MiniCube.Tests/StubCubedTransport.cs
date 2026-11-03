// Test double for ICubedTransport. Returns canned cubed outcomes and counts
// invocations. It replaces process invocation only — never the cubed protocol
// itself (D3 ruled the live protocol; translation is verified against the
// real workload contract separately).

namespace MiniConcierge.Adapters.MiniCube.Tests;

internal sealed class StubCubedTransport : ICubedTransport
{
    private readonly Func<string, CubedAdmitResult> _respond;

    public StubCubedTransport(CubedAdmitResult result)
        : this(_ => result)
    {
    }

    public StubCubedTransport(Func<string, CubedAdmitResult> respond)
    {
        _respond = respond;
    }

    public int Invocations { get; private set; }

    public string? LastEnvelopeJson { get; private set; }

    public Task<CubedAdmitResult> AdmitAsync(
        string workloadJson,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        Invocations++;
        LastEnvelopeJson = workloadJson;
        return Task.FromResult(_respond(workloadJson));
    }

    public static CubedAdmitResult Allow(string decisionId = "d-001") =>
        new(
            CubedDecisionOutcome.Allow,
            decisionId,
            Array.Empty<string>(),
            $"decision: ALLOW {decisionId}",
            0);

    public static CubedAdmitResult Deny(string reason = "standing policy") =>
        new(
            CubedDecisionOutcome.Deny,
            "d-002",
            new[] { reason },
            "decision: DENY d-002",
            2);
}
