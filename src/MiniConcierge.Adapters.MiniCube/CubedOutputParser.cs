// Parses `cubed.py admit` stdout into a CubedAdmitResult.
// Observed format (cubed/cubed.py cmd_admit):
//   workload: <label> <version>
//   artifact: <digest>
//   decision: ALLOW|DENY|REVIEW <decision_id>
//   reason:   <reason>
// or, on refusal: "REFUSED: <message>" with a non-zero exit code.
// The parser never throws on malformed output: anything unparseable becomes
// Refused with the raw output preserved as the reason (failure normalization).

namespace MiniConcierge.Adapters.MiniCube;

public static class CubedOutputParser
{
    public static CubedAdmitResult Parse(int exitCode, string standardOutput)
    {
        var raw = standardOutput ?? string.Empty;
        var lines = raw.Split('\n');

        foreach (var line in lines)
        {
            var trimmed = line.TrimStart();
            if (trimmed.StartsWith("REFUSED:", StringComparison.Ordinal))
            {
                return new CubedAdmitResult(
                    CubedDecisionOutcome.Refused,
                    null,
                    new[] { trimmed["REFUSED:".Length..].Trim() },
                    raw,
                    exitCode);
            }
        }

        string? decisionId = null;
        string? reason = null;
        CubedDecisionOutcome? outcome = null;

        foreach (var line in lines)
        {
            var trimmed = line.TrimStart();
            if (trimmed.StartsWith("decision:", StringComparison.Ordinal))
            {
                var rest = trimmed["decision:".Length..].Trim()
                    .Split(' ', StringSplitOptions.RemoveEmptyEntries);
                if (rest.Length >= 1)
                {
                    outcome = rest[0] switch
                    {
                        "ALLOW" => CubedDecisionOutcome.Allow,
                        "DENY" => CubedDecisionOutcome.Deny,
                        "REVIEW" => CubedDecisionOutcome.Review,
                        _ => (CubedDecisionOutcome?)null,
                    };
                    decisionId = rest.Length >= 2 ? rest[1] : null;
                }
            }
            else if (trimmed.StartsWith("reason:", StringComparison.Ordinal))
            {
                reason = trimmed["reason:".Length..].Trim();
            }
        }

        if (outcome is null)
        {
            return new CubedAdmitResult(
                CubedDecisionOutcome.Refused,
                null,
                new[] { "unparseable cubed admit output" },
                raw,
                exitCode);
        }

        var reasons = reason is not null
            ? new[] { reason }
            : Array.Empty<string>();

        return new CubedAdmitResult(outcome.Value, decisionId, reasons, raw, exitCode);
    }
}
