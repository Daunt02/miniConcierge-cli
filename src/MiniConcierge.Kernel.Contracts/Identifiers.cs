// Strong identifiers for the kernel execution contract surface.
// Records (value semantics); no behavior.

namespace MiniConcierge.Kernel.Contracts;

/// <summary>Mission identity (cf. §17 invocation envelope).</summary>
public sealed record MissionId(string Value);

/// <summary>Mission-slice identity (cf. §17 invocation envelope).</summary>
public sealed record MissionSliceId(string Value);

/// <summary>Capability identity, e.g. "minicube.execute".</summary>
public sealed record CapabilityId(string Value);

/// <summary>Authorization identity issued by miniGovern (cf. §17).</summary>
public sealed record AuthorizationId(string Value);

/// <summary>Invocation identity for a single execution attempt (cf. §17).</summary>
public sealed record InvocationId(string Value);

/// <summary>Submission identity returned by the execution port.</summary>
public sealed record SubmissionId(string Value);

/// <summary>Adapter identity, e.g. "minicube.execution-adapter".</summary>
public sealed record AdapterId(string Value);

/// <summary>Adapter version.</summary>
public sealed record AdapterVersion(string Value);

/// <summary>Contract identity in "contract-id@version" form.</summary>
public sealed record ContractId(string Value);

/// <summary>Protocol identity, e.g. "minicube.protocol/v1".</summary>
public sealed record ProtocolId(string Value);

/// <summary>Correlation identity for tracing a submission end to end.</summary>
public sealed record CorrelationId(string Value);
