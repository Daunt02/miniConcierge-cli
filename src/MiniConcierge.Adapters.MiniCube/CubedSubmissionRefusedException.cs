// Fail-closed refusal: the cubed supervisor did not ALLOW the workload.
// The adapter surfaces cubed's govern() decision and never overrides it
// (§45: OutputAuthority ≤ InputAuthority).

namespace MiniConcierge.Adapters.MiniCube;

/// <summary>
/// Thrown when the cubed supervisor refuses a submission (DENY, REVIEW, or
/// an unparseable/refused invocation). The adapter does not retry and does
// not reinterpret the decision.
/// </summary>
public sealed class CubedSubmissionRefusedException : Exception
{
    public CubedSubmissionRefusedException(CubedAdmitResult result)
        : base(FormatMessage(result))
    {
        Result = result;
    }

    public CubedAdmitResult Result { get; }

    private static string FormatMessage(CubedAdmitResult result)
    {
        var reasons = result.Reasons.Count > 0
            ? string.Join("; ", result.Reasons)
            : "no reason given";
        return $"Cubed supervisor refused the submission (outcome: {result.Outcome}): {reasons}";
    }
}
