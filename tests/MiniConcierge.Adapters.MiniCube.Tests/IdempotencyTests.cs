// AC4 — EffectClass + idempotency keys (§17): the same IdempotencyKey
// submitted twice performs a single transport invocation and returns the
// identical submission. The adapter never retries internally.

using Xunit;

namespace MiniConcierge.Adapters.MiniCube.Tests;

public sealed class IdempotencyTests
{
    [Fact]
    public async Task SameKey_Twice_SingleTransportCall_IdenticalSubmission()
    {
        var transport = new StubCubedTransport(StubCubedTransport.Allow("d-100"));
        var adapter = TestFixtures.Adapter(transport: transport);
        var request = TestFixtures.Authorized();

        var first = await adapter.SubmitAsync(request, CancellationToken.None);
        var second = await adapter.SubmitAsync(request, CancellationToken.None);

        Assert.Equal(1, transport.Invocations);
        Assert.Equal(first, second);
    }

    [Fact]
    public async Task DifferentKeys_TwoTransportCalls()
    {
        var transport = new StubCubedTransport(StubCubedTransport.Allow());
        var adapter = TestFixtures.Adapter(transport: transport);

        await adapter.SubmitAsync(
            TestFixtures.Authorized(authId: "a-001"), CancellationToken.None);
        await adapter.SubmitAsync(
            TestFixtures.Authorized(authId: "a-002"), CancellationToken.None);

        Assert.Equal(2, transport.Invocations);
    }

    [Fact]
    public async Task RefusedSubmission_IsNotMemoized()
    {
        // Failures are not memoized: re-presenting a refused submission
        // re-attempts (and is re-refused while cubed's decision stands).
        // The adapter itself still never retries internally: one transport
        // call per SubmitAsync invocation.
        var transport = new StubCubedTransport(StubCubedTransport.Deny());
        var adapter = TestFixtures.Adapter(transport: transport);
        var request = TestFixtures.Authorized();

        await Assert.ThrowsAsync<CubedSubmissionRefusedException>(() =>
            adapter.SubmitAsync(request, CancellationToken.None).AsTask());
        await Assert.ThrowsAsync<CubedSubmissionRefusedException>(() =>
            adapter.SubmitAsync(request, CancellationToken.None).AsTask());

        Assert.Equal(2, transport.Invocations);
    }

    [Fact]
    public async Task CancelledToken_AbortsBeforeTransport()
    {
        var transport = new StubCubedTransport(StubCubedTransport.Allow());
        var adapter = TestFixtures.Adapter(transport: transport);
        using var cts = new CancellationTokenSource();
        cts.Cancel();

        await Assert.ThrowsAsync<OperationCanceledException>(() =>
            adapter.SubmitAsync(TestFixtures.Authorized(), cts.Token).AsTask());

        Assert.Equal(0, transport.Invocations);
    }
}
