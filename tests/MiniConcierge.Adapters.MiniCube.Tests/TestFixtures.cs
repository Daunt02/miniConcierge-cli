// Shared fixtures for the miniCube adapter tests.

using MiniConcierge.Kernel.Contracts;

namespace MiniConcierge.Adapters.MiniCube.Tests;

internal sealed class AllowVerifier : IAuthorizationReceiptVerifier
{
    public bool IsVerified(AuthorizationReceipt receipt) => true;
}

internal sealed class DenyVerifier : IAuthorizationReceiptVerifier
{
    public bool IsVerified(AuthorizationReceipt receipt) => false;
}

internal static class TestFixtures
{
    public static ExecutionRequest KernelRequest(
        string mission = "m-123",
        string slice = "s-007",
        string capability = "minicube.execute",
        IReadOnlyDictionary<string, string>? parameters = null) =>
        new(
            new MissionId(mission),
            new MissionSliceId(slice),
            new CapabilityId(capability),
            parameters ?? new Dictionary<string, string> { ["b"] = "2", ["a"] = "1" });

    public static AuthorizationReceipt Receipt(string capability = "minicube.execute") =>
        new(
            new AuthorizationId("a-991"),
            "miniGovern",
            DateTimeOffset.UtcNow.AddMinutes(-1),
            DateTimeOffset.UtcNow.AddHours(1),
            new CapabilityId(capability),
            "scope:test",
            "sig:test");

    public static AuthorizedExecutionRequest Authorized(
        IAuthorizationReceiptVerifier? verifier = null,
        string capability = "minicube.execute",
        string authId = "a-991",
        IReadOnlyDictionary<string, string>? parameters = null)
    {
        var req = KernelRequest(capability: capability, parameters: parameters);
        var receipt = Receipt(capability) with { Id = new AuthorizationId(authId) };
        var key = IdempotencyKey.For(req.MissionId, req.SliceId, receipt.Id);
        return AuthorizedExecutionRequest.FromVerifiedReceipt(
            req, receipt, key, verifier ?? new AllowVerifier());
    }

    public static CapabilityGrant Grant(
        string capability = "minicube.execute",
        string operation = "execute",
        string? network = "none",
        long maxBytes = 256L * 1024L * 1024L,
        int deadlineSeconds = 30) =>
        new(
            new CapabilityId(capability),
            "resource:test",
            operation,
            network,
            maxBytes,
            TimeSpan.FromSeconds(deadlineSeconds),
            "cred:test");

    public static MiniCubeExecutionAdapter Adapter(
        IAuthorizationReceiptVerifier? verifier = null,
        CapabilityGrant? grant = null,
        ICubedTransport? transport = null) =>
        new(
            verifier ?? new AllowVerifier(),
            grant ?? Grant(),
            transport ?? new StubCubedTransport(StubCubedTransport.Allow()));
}
