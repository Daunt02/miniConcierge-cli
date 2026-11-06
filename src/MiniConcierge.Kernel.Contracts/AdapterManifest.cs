// Adapter manifest — §7 of adapter-architecture-PROPOSAL-2026-10-08.
// Declarative capability discovery: each adapter publishes a manifest.
// The registry is descriptive, never authoritative (§9): the manifest feeds
// policy evaluation; it does not grant permission.

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// Declarative manifest published by an adapter.
/// <see cref="CapabilityEffects"/> keys are <see cref="CapabilityId.Value"/>
/// strings, so the manifest has a direct JSON interchange form (§7).
/// </summary>
public sealed record AdapterManifest(
    AdapterId Id,
    AdapterVersion Version,
    ContractId Contract,
    IReadOnlySet<CapabilityId> Capabilities,
    IReadOnlyDictionary<string, EffectClass> CapabilityEffects,
    IReadOnlySet<ProtocolId> Protocols,
    ResourceProfile Resources,
    SecurityProfile Security,
    ProvenanceProfile Provenance,
    CompatibilityProfile Compatibility);

/// <summary>Resource requirements declared by the adapter.</summary>
public sealed record ResourceProfile(
    long MaxMemoryBytes,
    TimeSpan MaxCpuTime,
    bool RequiresExternalNetwork);

/// <summary>Security metadata declared by the adapter.</summary>
public sealed record SecurityProfile(
    bool RequiresCredentials,
    IReadOnlySet<string> CredentialRefs,
    bool HandlesSensitiveData);

/// <summary>Provenance requirements declared by the adapter.</summary>
public sealed record ProvenanceProfile(
    bool EmitsReceipts,
    bool SupportsReplay);

/// <summary>Compatibility metadata declared by the adapter.</summary>
public sealed record CompatibilityProfile(
    string MinKernelVersion,
    IReadOnlySet<string> SupportedPlatforms);
