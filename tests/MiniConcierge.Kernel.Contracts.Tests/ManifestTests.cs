// AC2 — manifest entries validate against the manifest schema.
// The schema is canonical in two forms: the AdapterManifest record (C#) and
// AdapterManifest.schema.json (interchange). This test builds the execution-port
// entry, serializes it, and structurally validates it against the schema's
// required properties using only System.Text.Json (no external validator).

using System.Text.Json;
using MiniConcierge.Kernel.Contracts;
using Xunit;

namespace MiniConcierge.Kernel.Contracts.Tests;

public sealed class ManifestTests
{
    private static AdapterManifest ExecutionPortEntry() => new(
        Id: new AdapterId("minicube.execution-adapter"),
        Version: new AdapterVersion("0.1.0"),
        Contract: WellKnown.ExecutionPortContract,
        Capabilities: new HashSet<CapabilityId> { WellKnown.ExecuteCapability },
        CapabilityEffects: new Dictionary<string, EffectClass>
        {
            [WellKnown.ExecuteCapability.Value] = EffectClass.NonIdempotentWrite
        },
        Protocols: new HashSet<ProtocolId> { WellKnown.MiniCubeProtocol },
        Resources: new ResourceProfile(
            MaxMemoryBytes: 256L * 1024 * 1024,
            MaxCpuTime: TimeSpan.FromSeconds(30),
            RequiresExternalNetwork: false),
        Security: new SecurityProfile(
            RequiresCredentials: true,
            CredentialRefs: new HashSet<string> { "cred:minicube-local" },
            HandlesSensitiveData: false),
        Provenance: new ProvenanceProfile(
            EmitsReceipts: true,
            SupportsReplay: true),
        Compatibility: new CompatibilityProfile(
            MinKernelVersion: "0.1.0",
            SupportedPlatforms: new HashSet<string> { "linux-x64" }));

    [Fact]
    public void CapabilityEffectsCoverEveryDeclaredCapability()
    {
        var entry = ExecutionPortEntry();

        Assert.Subset(
            new HashSet<string>(entry.CapabilityEffects.Keys),
            new HashSet<string>(entry.Capabilities.Select(c => c.Value)));
    }

    [Fact]
    public void SerializedEntrySatisfiesSchemaRequiredProperties()
    {
        var entry = ExecutionPortEntry();
        var json = JsonSerializer.Serialize(entry, new JsonSerializerOptions
        {
            PropertyNamingPolicy = JsonNamingPolicy.CamelCase
        });

        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;

        // Mirrors AdapterManifest.schema.json "required".
        foreach (var required in new[]
                 {
                     "id", "version", "contract", "capabilities", "capabilityEffects",
                     "protocols", "resources", "security", "provenance", "compatibility"
                 })
        {
            Assert.True(root.TryGetProperty(required, out _),
                $"Missing required manifest property: {required}");
        }

        // contract id@version shape.
        var contract = root.GetProperty("contract").GetProperty("value").GetString();
        Assert.Matches(@"^[a-z0-9.-]+@[a-zA-Z0-9.-]+$", contract);

        // Every declared capability (by id value) has exactly one EffectClass entry.
        var capabilityIds = root.GetProperty("capabilities")
            .EnumerateArray()
            .Select(e => e.GetProperty("value").GetString()!)
            .ToHashSet();
        var effectKeys = root.GetProperty("capabilityEffects")
            .EnumerateObject()
            .Select(p => p.Name)
            .ToHashSet();
        Assert.Subset(effectKeys, capabilityIds);
        Assert.Equal(capabilityIds.Count, effectKeys.Count);

        // EffectClass values are within the §16 enum range.
        foreach (var effect in root.GetProperty("capabilityEffects").EnumerateObject())
        {
            Assert.Equal(JsonValueKind.Number, effect.Value.ValueKind);
            Assert.True(Enum.IsDefined(typeof(EffectClass), effect.Value.GetInt32()),
                $"EffectClass out of range: {effect.Value.GetInt32()}");
        }
    }
}
