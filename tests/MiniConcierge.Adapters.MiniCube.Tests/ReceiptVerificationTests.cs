// AC2 — the adapter verifies the AuthorizationReceipt and never creates one.
// Missing/invalid receipts are rejected; no issuance path exists.

using System.Reflection;
using MiniConcierge.Kernel.Contracts;
using Xunit;

namespace MiniConcierge.Adapters.MiniCube.Tests;

public sealed class ReceiptVerificationTests
{
    [Fact]
    public async Task DenyVerifier_RejectsBeforeTransport()
    {
        var transport = new StubCubedTransport(StubCubedTransport.Allow());
        var adapter = TestFixtures.Adapter(
            verifier: new DenyVerifier(), transport: transport);
        var request = TestFixtures.Authorized(verifier: new AllowVerifier());

        await Assert.ThrowsAsync<UnauthorizedExecutionException>(() =>
            adapter.SubmitAsync(request, CancellationToken.None).AsTask());

        Assert.Equal(0, transport.Invocations);
    }

    [Fact]
    public void Adapter_HasNoReceiptIssuancePath()
    {
        var methods = typeof(MiniCubeExecutionAdapter)
            .GetMethods(BindingFlags.Public | BindingFlags.NonPublic |
                        BindingFlags.Instance | BindingFlags.Static);

        Assert.DoesNotContain(methods,
            m => m.ReturnType == typeof(AuthorizationReceipt));
        Assert.DoesNotContain(methods,
            m => m.ReturnType == typeof(AuthorizedExecutionRequest));
    }

    [Fact]
    public void Adapter_CannotSelfAuthorize_NoFactorySurface()
    {
        var adapterType = typeof(MiniCubeExecutionAdapter);

        // The only public constructor takes (verifier, grant, transport):
        // there is no parameterless construction and no static factory that
        // could mint an authorized request.
        var ctors = adapterType.GetConstructors();
        Assert.Single(ctors);
        Assert.Equal(3, ctors[0].GetParameters().Length);

        Assert.DoesNotContain(
            adapterType.GetMethods(BindingFlags.Public | BindingFlags.Static),
            m => m.Name.Contains("Authoriz", StringComparison.Ordinal)
                 && m.ReturnType == typeof(AuthorizedExecutionRequest));
    }

    [Fact]
    public async Task NullRequest_Rejected()
    {
        var adapter = TestFixtures.Adapter();

        await Assert.ThrowsAsync<ArgumentNullException>(() =>
            adapter.SubmitAsync(null!, CancellationToken.None).AsTask());
    }
}
