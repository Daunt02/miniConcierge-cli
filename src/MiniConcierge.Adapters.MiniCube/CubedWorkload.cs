// The cubed nine-field workload envelope (cubed/workload.py, spec section 3).
// Field names and shapes mirror the validator exactly: W-1 identity, W-2
// artifact ref, W-3 inputs, W-4 outputs, W-5 capabilities, W-6 ceilings,
// W-7 exec policy, W-8 state contract, W-9 receipt contract, plus the
// lane (runtime) and workload_class fields the validator enforces.
// Serialization is deterministic: fixed property order, no indentation,
// inputs sorted by name at translation time.

using System.Text.Json.Serialization;

namespace MiniConcierge.Adapters.MiniCube;

public sealed record CubedInput(
    [property: JsonPropertyName("name")] string Name,
    [property: JsonPropertyName("value")] string Value);

public sealed record CubedOutput(
    [property: JsonPropertyName("name")] string Name);

public sealed record CubedCeilings(
    [property: JsonPropertyName("ram_mb")] long RamMb,
    [property: JsonPropertyName("cpu_s")] long CpuS,
    [property: JsonPropertyName("wall_s")] long WallS,
    [property: JsonPropertyName("writes_mb")] long WritesMb);

public sealed record CubedPolicy(
    [property: JsonPropertyName("retry")] string Retry,
    [property: JsonPropertyName("network")] string Network,
    [property: JsonPropertyName("authorization")] string Authorization,
    [property: JsonPropertyName("battery_min")] int BatteryMin);

public sealed record CubedState(
    [property: JsonPropertyName("reads")] IReadOnlyList<string> Reads,
    [property: JsonPropertyName("writes")] IReadOnlyList<string> Writes);

public sealed record CubedReceiptContract(
    [property: JsonPropertyName("on")] IReadOnlyList<string> On,
    [property: JsonPropertyName("verdict")] string Verdict);

/// <summary>
/// The nine-field workload envelope submitted to `cubed.py admit`.
/// </summary>
public sealed record CubedWorkload(
    [property: JsonPropertyName("workload")] string Workload,
    [property: JsonPropertyName("version")] string Version,
    [property: JsonPropertyName("artifact")] string Artifact,
    [property: JsonPropertyName("runtime")] string Runtime,
    [property: JsonPropertyName("entry")] IReadOnlyList<string> Entry,
    [property: JsonPropertyName("inputs")] IReadOnlyList<CubedInput> Inputs,
    [property: JsonPropertyName("outputs")] IReadOnlyList<CubedOutput> Outputs,
    [property: JsonPropertyName("capabilities")] IReadOnlyList<string> Capabilities,
    [property: JsonPropertyName("ceilings")] CubedCeilings Ceilings,
    [property: JsonPropertyName("policy")] CubedPolicy Policy,
    [property: JsonPropertyName("state")] CubedState State,
    [property: JsonPropertyName("receipt")] CubedReceiptContract Receipt,
    [property: JsonPropertyName("workload_class")] string WorkloadClass);
