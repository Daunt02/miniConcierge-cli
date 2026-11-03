// The parsed outcome of a `cubed.py admit` invocation. Provider-scoped:
// this describes what the cubed supervisor decided, never a kernel-level
// success claim (ProviderSuccess ≠ KernelSuccess, §45).

namespace MiniConcierge.Adapters.MiniCube;

/// <summary>Cubed govern() outcomes as observed on the CLI surface.</summary>
public enum CubedDecisionOutcome
{
    Allow,
    Deny,
    Review,
    Refused,
}

public sealed record CubedAdmitResult(
    CubedDecisionOutcome Outcome,
    string? DecisionId,
    IReadOnlyList<string> Reasons,
    string RawOutput,
    int ExitCode);
