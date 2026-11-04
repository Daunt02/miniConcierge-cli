// TapClaim: the event plus its disposition and, when consumed, the exact
// state transition it effected. Verbatim is preserved byte-for-byte;
// interpretation is recorded separately and labeled — never merged.

namespace MiniConcierge.TapChannel;

/// <summary>The exact state transition a consumed tap effected, if any.</summary>
public sealed record StateTransition
{
    /// <summary>"InteractionRecorded" (no authorization effect) or "AuthorizationGranted".</summary>
    public required string Kind { get; init; }

    /// <summary>The slice the transition concerns. Null when no slice was named.</summary>
    public string? SliceName { get; init; }

    /// <summary>The formed authorization request. Set only for AuthorizationGranted.</summary>
    public AuthorizationRequest? Authorization { get; init; }
}

/// <summary>
/// A governed claim over one ingress event: the event, its disposition,
/// the byte-for-byte verbatim, and the transition it effected (if any).
/// </summary>
public sealed record TapClaim
{
    public required string ClaimId { get; init; }
    public required TapEvent Event { get; init; }
    public required TapDisposition Disposition { get; init; }

    /// <summary>Byte-for-byte copy of the event's verbatim text at ingest time.</summary>
    public required string Verbatim { get; init; }

    /// <summary>
    /// Interpretation, if any — recorded separately and labeled as interpretation.
    /// Never merged into Verbatim.
    /// </summary>
    public string? Interpretation { get; init; }

    /// <summary>
    /// The exact state transition effected. Null when the tap was recorded
    /// without transitioning state (interaction) or was declined/duplicated.
    /// </summary>
    public StateTransition? Transition { get; init; }

    /// <summary>For duplicates: the claim id of the existing claim this tap duplicates.</summary>
    public string? DuplicateOfClaimId { get; init; }

    /// <summary>For declines: the rule that declined the tap.</summary>
    public string? DeclineRule { get; init; }

    /// <summary>
    /// D2: mission-dir-style record reference mirroring the ad-hoc layout,
    /// e.g. "missions/MINIACTUATION-PROPOSAL/SLICE-ii-CLAIMS/tapclaim-….md".
    /// A reference string — the reference model never writes real mission dirs.
    /// </summary>
    public required string RecordReference { get; init; }

    public required DateTimeOffset ClaimedAtUtc { get; init; }
}

/// <summary>
/// An explicitly-designated authorization selector: the single-use key it
/// designates, the exact verbatim label presented, and the slice it authorizes.
/// A tap is an authorization only when it matches a designated selector AND
/// its verbatim text matches the designated label byte-for-byte.
/// </summary>
public sealed record DesignatedSelector
{
    public required string SelectorKey { get; init; }
    public required string DesignatedLabel { get; init; }
    public required string SliceName { get; init; }
    public required string Bounds { get; init; }
}
