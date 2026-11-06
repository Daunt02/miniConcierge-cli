// The adapter's own declarative manifest (§7). The registry is descriptive,
// never authoritative: this feeds policy evaluation; it does not grant
// permission.

using MiniConcierge.Kernel.Contracts;

namespace MiniConcierge.Adapters.MiniCube;

/// <summary>
/// Manifest published by the miniCube execution adapter.
/// </summary>
public static class MiniCubeAdapterManifest
{
    public static AdapterManifest Create() => new(
        Id: new AdapterId("minicube.execution-adapter"),
        Version: new AdapterVersion("0.1.0"),
        Contract: WellKnown.ExecutionPortContract,
        Capabilities: new HashSet<CapabilityId> { WellKnown.ExecuteCapability },
        CapabilityEffects: new Dictionary<string, EffectClass>
        {
            [WellKnown.ExecuteCapability.Value] = EffectClass.NonIdempotentWrite,
        },
        Protocols: new HashSet<ProtocolId> { WellKnown.MiniCubeProtocol },
        Resources: new ResourceProfile(
            MaxMemoryBytes: 256L * 1024L * 1024L,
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
}
