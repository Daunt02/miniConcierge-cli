// AuthorizationRequest: formed ONLY from a consumed designated authorization
// tap, via the adapter. No public constructor exists — the adapter records
// and enforces; it never manufactures authority.

namespace MiniConcierge.TapChannel;

/// <summary>
/// The authorization request formed when a designated authorization tap is
/// consumed. Names the exact slice, its bounds, and the single-use grant.
/// Obtainable only through <see cref="TapChannelIngressAdapter"/> ingest of
/// a designated tap — there is no other construction path.
/// </summary>
public sealed class AuthorizationRequest
{
    private AuthorizationRequest(
        string sliceName,
        string bounds,
        string singleUseGrant,
        string verbatimLabel,
        DateTimeOffset formedAtUtc)
    {
        SliceName = sliceName;
        Bounds = bounds;
        SingleUseGrant = singleUseGrant;
        VerbatimLabel = verbatimLabel;
        FormedAtUtc = formedAtUtc;
    }

    public string SliceName { get; }
    public string Bounds { get; }
    public string SingleUseGrant { get; }
    public string VerbatimLabel { get; }
    public DateTimeOffset FormedAtUtc { get; }

    /// <summary>
    /// The single construction path: a consumed designated tap's claim plus
    /// the selector it matched. Anything else throws — authority is never
    /// manufactured.
    /// </summary>
    internal static AuthorizationRequest FromDesignatedTap(TapClaim claim, DesignatedSelector selector)
    {
        ArgumentNullException.ThrowIfNull(claim);
        ArgumentNullException.ThrowIfNull(selector);

        if (claim.Disposition != TapDisposition.Consumed)
        {
            throw new InvalidOperationException(
                $"Cannot form an AuthorizationRequest from a {claim.Disposition} claim " +
                $"('{claim.ClaimId}'): only consumed designated taps form requests.");
        }

        if (!string.Equals(claim.Verbatim, selector.DesignatedLabel, StringComparison.Ordinal))
        {
            throw new InvalidOperationException(
                $"Claim '{claim.ClaimId}' verbatim does not match the designated label; " +
                "refusing to form an authorization request.");
        }

        return new AuthorizationRequest(
            selector.SliceName,
            selector.Bounds,
            claim.Event.SingleUseKey,
            claim.Verbatim,
            DateTimeOffset.UtcNow);
    }
}
