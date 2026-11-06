// AC1 — the type-level authorization boundary.
// These tests assert that the ONLY construction path for
// AuthorizedExecutionRequest requires a verified AuthorizationReceipt.
// A companion negative compile check (see execution report) proves that
// `new AuthorizedExecutionRequest(bareRequest)` does not compile.

using System.Reflection;
using MiniConcierge.Kernel.Contracts;
using Xunit;

namespace MiniConcierge.Kernel.Contracts.Tests;

public sealed class AuthorizedExecutionRequestTests
{
    private sealed class AllowAllVerifier : IAuthorizationReceiptVerifier
    {
        public bool IsVerified(AuthorizationReceipt receipt) => true;
    }

    private sealed class DenyAllVerifier : IAuthorizationReceiptVerifier
    {
        public bool IsVerified(AuthorizationReceipt receipt) => false;
    }

    private static ExecutionRequest BareRequest() => new(
        new MissionId("m-123"),
        new MissionSliceId("s-007"),
        new CapabilityId("minicube.execute"),
        new Dictionary<string, string> { ["op"] = "probe" });

    private static AuthorizationReceipt Receipt() => new(
        new AuthorizationId("a-991"),
        Issuer: "miniGovern",
        IssuedAt: DateTimeOffset.UtcNow.AddMinutes(-1),
        ExpiresAt: DateTimeOffset.UtcNow.AddMinutes(5),
        Capability: new CapabilityId("minicube.execute"),
        Scope: "mission:m-123",
        Signature: "sig:stub");

    [Fact]
    public void NoPublicInstanceConstructorsExist()
    {
        var ctors = typeof(AuthorizedExecutionRequest)
            .GetConstructors(BindingFlags.Public | BindingFlags.Instance);

        Assert.Empty(ctors);
    }

    [Fact]
    public void SingleConstructionPathIsFromVerifiedReceipt()
    {
        var factory = typeof(AuthorizedExecutionRequest).GetMethod(
            nameof(AuthorizedExecutionRequest.FromVerifiedReceipt),
            BindingFlags.Public | BindingFlags.Static);

        Assert.NotNull(factory);
        var parameters = factory!.GetParameters();
        Assert.Contains(parameters, p => p.ParameterType == typeof(ExecutionRequest));
        Assert.Contains(parameters, p => p.ParameterType == typeof(AuthorizationReceipt));
        Assert.Contains(parameters, p => p.ParameterType == typeof(IdempotencyKey));
        Assert.Contains(parameters, p => p.ParameterType == typeof(IAuthorizationReceiptVerifier));
    }

    [Fact]
    public void FactoryRejectsUnverifiedReceipt()
    {
        var key = IdempotencyKey.For(
            new MissionId("m-123"),
            new MissionSliceId("s-007"),
            new AuthorizationId("a-991"));

        Assert.Throws<UnauthorizedExecutionException>(() =>
            AuthorizedExecutionRequest.FromVerifiedReceipt(
                BareRequest(), Receipt(), key, new DenyAllVerifier()));
    }

    [Fact]
    public void FactoryAcceptsVerifiedReceiptAndBindsAllParts()
    {
        var request = BareRequest();
        var receipt = Receipt();
        var key = IdempotencyKey.For(
            new MissionId("m-123"),
            new MissionSliceId("s-007"),
            new AuthorizationId("a-991"));

        var authorized = AuthorizedExecutionRequest.FromVerifiedReceipt(
            request, receipt, key, new AllowAllVerifier());

        Assert.Same(request, authorized.Request);
        Assert.Same(receipt, authorized.Receipt);
        Assert.Same(key, authorized.IdempotencyKey);
    }

    [Fact]
    public void FactoryRejectsNullArguments()
    {
        var key = IdempotencyKey.For(
            new MissionId("m-123"),
            new MissionSliceId("s-007"),
            new AuthorizationId("a-991"));

        Assert.Throws<ArgumentNullException>(() =>
            AuthorizedExecutionRequest.FromVerifiedReceipt(
                null!, Receipt(), key, new AllowAllVerifier()));
    }
}
