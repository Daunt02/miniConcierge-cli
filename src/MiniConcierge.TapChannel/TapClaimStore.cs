// Claim stores. The store is the sibling-session sweep made concrete: it is
// queryable across adapter instances, so a second instance detects the
// first instance's claims. D2: the file-backed store mirrors the mission-dir
// record layout and writes only within its own root.

using System.Collections.Concurrent;

namespace MiniConcierge.TapChannel;

/// <summary>Claim store contract: by-claim-id and by-single-use-key lookup.</summary>
public interface ITapClaimStore
{
    /// <summary>Adds the claim. False when the claim id is already present.</summary>
    bool TryAdd(TapClaim claim);

    bool TryGet(string claimId, out TapClaim? claim);

    /// <summary>
    /// The sibling-session sweep: finds the live claim for a single-use key,
    /// regardless of which adapter instance recorded it.
    /// </summary>
    bool TryGetBySingleUseKey(string singleUseKey, out TapClaim? claim);

    IReadOnlyList<TapClaim> GetAll();
}

/// <summary>In-memory store. Shared across adapter instances to model the sweep.</summary>
public sealed class InMemoryTapClaimStore : ITapClaimStore
{
    private readonly ConcurrentDictionary<string, TapClaim> _byId = new(StringComparer.Ordinal);
    private readonly ConcurrentDictionary<string, TapClaim> _bySingleUseKey = new(StringComparer.Ordinal);

    public bool TryAdd(TapClaim claim)
    {
        ArgumentNullException.ThrowIfNull(claim);

        if (!_byId.TryAdd(claim.ClaimId, claim))
        {
            return false;
        }

        // Only consumed claims occupy the single-use key. Duplicates never
        // overwrite the original mapping (zero state change), and declined
        // taps consume nothing — a refused presentation must not block a
        // later well-formed one.
        if (claim.Disposition == TapDisposition.Consumed)
        {
            _bySingleUseKey.TryAdd(claim.Event.SingleUseKey, claim);
        }

        return true;
    }

    public bool TryGet(string claimId, out TapClaim? claim) =>
        _byId.TryGetValue(claimId, out claim);

    public bool TryGetBySingleUseKey(string singleUseKey, out TapClaim? claim) =>
        _bySingleUseKey.TryGetValue(singleUseKey, out claim);

    public IReadOnlyList<TapClaim> GetAll() =>
        _byId.Values.OrderBy(c => c.ClaimedAtUtc).ToList();
}
