// Pure translation: kernel ExecutionRequest → cubed nine-field workload
// envelope. Deterministic: the same authorized request always produces
// byte-identical JSON. Every mapping is declared in code below; nothing is
// inferred. In particular the kernel→cubed capability mapping is a closed
// table keyed by the grant's operation — an unknown operation fails rather
// than guessing a capability (§45: never widen scope).

using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using MiniConcierge.Kernel.Contracts;

namespace MiniConcierge.Adapters.MiniCube;

public static class CubedWorkloadTranslator
{
    /// <summary>
    /// Declared kernel grant-operation → cubed capability namespace mapping.
    /// Closed table: unknown operations throw; capabilities are never inferred.
    /// </summary>
    public static readonly IReadOnlyDictionary<string, string> OperationCapabilities =
        new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["execute"] = "compute.",
            ["sense"] = "sense.",
            ["intake"] = "intake.",
            ["store"] = "store.",
            ["notify"] = "device.notify",
        };

    /// <summary>Cubed capability namespaces (workload.py CAPABILITY_NAMESPACES).</summary>
    public static readonly IReadOnlyList<string> CubedNamespaces = new[]
    {
        "intake.", "model.", "sense.", "net.", "store.", "api.", "device.",
        "mail.read", "mail.send", "env.read", "env.write", "compute.",
    };

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        WriteIndented = false,
    };

    private static readonly Regex Sha256Pattern =
        new(@"^sha256:[0-9a-f]{64}$", RegexOptions.Compiled);

    /// <summary>
    /// Translates an authorized request into a cubed workload envelope.
    /// Throws <see cref="UnauthorizedExecutionException"/> when the grant does
    /// not cover the requested capability (scope-narrowing, §45).
    /// </summary>
    public static CubedWorkload Translate(
        AuthorizedExecutionRequest request,
        CapabilityGrant grant)
    {
        ArgumentNullException.ThrowIfNull(request);
        ArgumentNullException.ThrowIfNull(grant);

        var kernelRequest = request.Request;

        // §45 OutputScope ⊆ InputAuthorizedScope: the grant must cover exactly
        // the requested capability. Anything else is refused, never widened.
        if (!string.Equals(kernelRequest.Capability.Value, grant.Capability.Value,
                StringComparison.Ordinal))
        {
            throw new UnauthorizedExecutionException(
                $"CapabilityGrant '{grant.Capability.Value}' does not cover " +
                $"requested capability '{kernelRequest.Capability.Value}'; " +
                "the adapter narrows scope only and refuses the rest.");
        }

        if (!OperationCapabilities.TryGetValue(grant.Operation, out var cubedCapability))
        {
            throw new InvalidOperationException(
                $"Grant operation '{grant.Operation}' has no declared cubed " +
                "capability mapping; capabilities are declared, never inferred.");
        }

        var missionId = kernelRequest.MissionId.Value;
        var sliceId = kernelRequest.SliceId.Value;

        var inputs = kernelRequest.Parameters
            .OrderBy(kv => kv.Key, StringComparer.Ordinal)
            .Select(kv => new CubedInput(kv.Key, kv.Value))
            .ToList();

        var ramMb = Math.Max(1L, grant.MaxBytes / (1024L * 1024L));
        var cpuS = Math.Max(1L, (long)grant.Deadline.TotalSeconds);
        // W-6: cubed requires writes_mb to be a positive integer ≤ 1536.
        // Derived from the grant like the other ceilings (grant-bounded).
        var writesMb = Math.Min(1536L, Math.Max(1L, grant.MaxBytes / (1024L * 1024L)));

        return new CubedWorkload(
            Workload: $"miniconcierge.{missionId}.{sliceId}",
            Version: "1.0.0",
            Artifact: ArtifactDigest(request),
            Runtime: "termux",
            Entry: new[] { "miniconcierge", "execute", missionId, sliceId },
            Inputs: inputs,
            Outputs: Array.Empty<CubedOutput>(),
            Capabilities: new[] { cubedCapability },
            Ceilings: new CubedCeilings(
                RamMb: ramMb,
                CpuS: cpuS,
                WallS: cpuS * 4,
                WritesMb: writesMb),
            Policy: new CubedPolicy(
                Retry: "none",
                Network: ValidNetworkPosture(grant.Network),
                // The kernel AuthorizationReceipt is the authority for this
                // submission. The adapter never mints cubed substrate tokens,
                // so the substrate authorization primitive stays "none".
                Authorization: "none",
                BatteryMin: 0),
            State: new CubedState(
                Reads: Array.Empty<string>(),
                Writes: Array.Empty<string>()),
            Receipt: new CubedReceiptContract(
                On: new[] { "admit", "exit", "verify" },
                Verdict: "required"),
            WorkloadClass: "standard");
    }

    /// <summary>Canonical JSON form of the envelope (deterministic).</summary>
    public static string ToJson(CubedWorkload workload)
    {
        ArgumentNullException.ThrowIfNull(workload);
        return JsonSerializer.Serialize(workload, JsonOptions);
    }

    /// <summary>
    /// Content digest of the authorized request: "sha256:&lt;64 hex&gt;".
    /// Identity rule (workload.py): names are labels; the content hash is
    /// the identity.
    /// </summary>
    public static string ArtifactDigest(AuthorizedExecutionRequest request)
    {
        ArgumentNullException.ThrowIfNull(request);
        var kernelRequest = request.Request;
        var sb = new StringBuilder();
        sb.Append(kernelRequest.MissionId.Value).Append('\n');
        sb.Append(kernelRequest.SliceId.Value).Append('\n');
        sb.Append(kernelRequest.Capability.Value).Append('\n');
        foreach (var kv in kernelRequest.Parameters
                     .OrderBy(kv => kv.Key, StringComparer.Ordinal))
        {
            sb.Append(kv.Key).Append('=').Append(kv.Value).Append('\n');
        }

        var hash = SHA256.HashData(Encoding.UTF8.GetBytes(sb.ToString()));
        return "sha256:" + Convert.ToHexString(hash).ToLowerInvariant();
    }

    public static bool IsValidArtifactDigest(string value) =>
        value is not null && Sha256Pattern.IsMatch(value);

    private static string ValidNetworkPosture(string? network) =>
        network switch
        {
            "any" or "unmetered" or "none" => network,
            _ => "none",
        };
}
