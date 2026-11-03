// Translation correctness: kernel ExecutionRequest → cubed workload envelope.
// Deterministic, declared mappings only, scope-narrowing enforced.

using System.Text.Json;
using System.Text.RegularExpressions;
using MiniConcierge.Kernel.Contracts;
using Xunit;

namespace MiniConcierge.Adapters.MiniCube.Tests;

public sealed class TranslationTests
{
    private static readonly string[] NineFields =
    {
        "workload", "version", "artifact", "runtime", "entry", "inputs",
        "outputs", "capabilities", "ceilings", "policy", "state", "receipt",
        "workload_class",
    };

    [Fact]
    public void Translate_IsDeterministic()
    {
        var request = TestFixtures.Authorized();
        var grant = TestFixtures.Grant();

        var first = CubedWorkloadTranslator.ToJson(
            CubedWorkloadTranslator.Translate(request, grant));
        var second = CubedWorkloadTranslator.ToJson(
            CubedWorkloadTranslator.Translate(request, grant));

        Assert.Equal(first, second);
    }

    [Fact]
    public void Envelope_HasNineContractFieldsWithValidShapes()
    {
        var json = CubedWorkloadTranslator.ToJson(
            CubedWorkloadTranslator.Translate(
                TestFixtures.Authorized(), TestFixtures.Grant()));

        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;

        foreach (var field in NineFields)
        {
            Assert.True(root.TryGetProperty(field, out _), $"missing field: {field}");
        }

        // W-2 artifact: sha256:<64 hex>
        var artifact = root.GetProperty("artifact").GetString();
        Assert.NotNull(artifact);
        Assert.Matches(new Regex(@"^sha256:[0-9a-f]{64}$"), artifact);

        // W-5 capabilities: non-empty, each in the cubed namespace set
        var caps = root.GetProperty("capabilities").EnumerateArray()
            .Select(e => e.GetString()!).ToList();
        Assert.NotEmpty(caps);
        foreach (var cap in caps)
        {
            Assert.Contains(
                CubedWorkloadTranslator.CubedNamespaces,
                ns => cap == ns || cap.StartsWith(ns, StringComparison.Ordinal));
        }

        // entry: non-empty argv
        Assert.NotEmpty(root.GetProperty("entry").EnumerateArray());

        // W-6 ceilings present; W-7 policy.retry is dag-owned ("none" here)
        Assert.True(root.GetProperty("ceilings").TryGetProperty("ram_mb", out _));
        Assert.Equal("none", root.GetProperty("policy").GetProperty("retry").GetString());

        // W-9 receipt contract
        Assert.True(root.GetProperty("receipt").TryGetProperty("on", out _));
    }

    [Fact]
    public void Inputs_AreSortedByName_ForDeterminism()
    {
        var parameters = new Dictionary<string, string>
        {
            ["zebra"] = "1", ["apple"] = "2", ["mango"] = "3",
        };
        var json = CubedWorkloadTranslator.ToJson(
            CubedWorkloadTranslator.Translate(
                TestFixtures.Authorized(parameters: parameters), TestFixtures.Grant()));

        using var doc = JsonDocument.Parse(json);
        var names = doc.RootElement.GetProperty("inputs").EnumerateArray()
            .Select(e => e.GetProperty("name").GetString()!).ToList();
        Assert.Equal(new[] { "apple", "mango", "zebra" }, names);
    }

    [Fact]
    public void GrantMismatch_IsRejected_NeverWidened()
    {
        var request = TestFixtures.Authorized(capability: "minicube.execute");
        var grant = TestFixtures.Grant(capability: "other.capability");

        Assert.Throws<UnauthorizedExecutionException>(() =>
            CubedWorkloadTranslator.Translate(request, grant));
    }

    [Fact]
    public void UnknownOperation_Throws_NeverInfersCapability()
    {
        var request = TestFixtures.Authorized();
        var grant = TestFixtures.Grant(operation: "teleport");

        Assert.Throws<InvalidOperationException>(() =>
            CubedWorkloadTranslator.Translate(request, grant));
    }

    [Fact]
    public void Ceilings_SatisfyCubedBounds()
    {
        // Regression: cubed's validator requires writes_mb to be a positive
        // integer ≤ 1536 (found firsthand via workload.validate()).
        var envelope = CubedWorkloadTranslator.Translate(
            TestFixtures.Authorized(), TestFixtures.Grant());

        Assert.True(envelope.Ceilings.WritesMb >= 1);
        Assert.True(envelope.Ceilings.WritesMb <= 1536);
        Assert.True(envelope.Ceilings.RamMb >= 1);
    }

    [Fact]
    public void DeclaredMapping_Execute_MapsToComputeNamespace()
    {
        var envelope = CubedWorkloadTranslator.Translate(
            TestFixtures.Authorized(), TestFixtures.Grant(operation: "execute"));

        Assert.Equal(new[] { "compute." }, envelope.Capabilities);
    }
}
