// Cubed `admit` output parsing: observed format → decision model.
// Malformed output normalizes to Refused (failure normalization, §44).

using Xunit;

namespace MiniConcierge.Adapters.MiniCube.Tests;

public sealed class ParserTests
{
    private const string AllowOutput =
        "workload: miniconcierge.m-123.s-007 1.0.0\n" +
        "artifact: sha256:abc123\n" +
        "decision: ALLOW d-42\n" +
        "reason:   STANDING-ALLOW\n";

    private const string DenyOutput =
        "workload: miniconcierge.m-123.s-007 1.0.0\n" +
        "artifact: sha256:abc123\n" +
        "decision: DENY d-43\n" +
        "reason:   OUTWARD-DENY\n";

    [Fact]
    public void ParsesAllow_WithDecisionId()
    {
        var result = CubedOutputParser.Parse(0, AllowOutput);

        Assert.Equal(CubedDecisionOutcome.Allow, result.Outcome);
        Assert.Equal("d-42", result.DecisionId);
        Assert.Equal(0, result.ExitCode);
    }

    [Fact]
    public void ParsesDeny_WithReason()
    {
        var result = CubedOutputParser.Parse(2, DenyOutput);

        Assert.Equal(CubedDecisionOutcome.Deny, result.Outcome);
        Assert.Equal("d-43", result.DecisionId);
        Assert.Contains("OUTWARD-DENY", result.Reasons[0]);
    }

    [Fact]
    public void ParsesRefused()
    {
        var result = CubedOutputParser.Parse(1, "REFUSED: admission refused: W-2 bad digest\n");

        Assert.Equal(CubedDecisionOutcome.Refused, result.Outcome);
        Assert.Contains("admission refused", result.Reasons[0]);
    }

    [Fact]
    public void MalformedOutput_NormalizesToRefused()
    {
        var result = CubedOutputParser.Parse(1, "totally unexpected output\n");

        Assert.Equal(CubedDecisionOutcome.Refused, result.Outcome);
        Assert.NotEmpty(result.Reasons);
        // Raw output preserved for diagnosis.
        Assert.Contains("totally unexpected", result.RawOutput);
    }

    [Fact]
    public void UnknownDecisionWord_NormalizesToRefused()
    {
        var result = CubedOutputParser.Parse(0, "decision: MAYBE d-99\n");

        Assert.Equal(CubedDecisionOutcome.Refused, result.Outcome);
    }
}
