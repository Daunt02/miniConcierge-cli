// TapChannelIngressAdapter: the tap channel as a governed ingress adapter.
// Reference model — it never contacts the live widget/tap runtime; every
// ingress event it sees is a fixture supplied by the caller.
//
// What the adapter does: validate provenance, enforce single-use, detect
// duplicates (including across instances via the shared store), preserve
// verbatim byte-for-byte, bind designated authorization selectors, form
// AuthorizationRequests from consumed designated taps, keep a queryable audit.
//
// What the adapter never does: create authority, transition state on a
// non-designated tap, merge interpretation into verbatim, or write outside
// its claim store.

namespace MiniConcierge.TapChannel;

/// <summary>
/// Reference implementation of the tap-channel ingress adapter.
/// </summary>
public sealed class TapChannelIngressAdapter
{
    private const string RuleProvenance = "PROVENANCE: every tap carries complete provenance; missing or empty fields are declined, never inferred.";
    private const string RuleDesignationMismatch = "DESIGNATION: verbatim label does not match the designated selector's label; underspecified or forged authorization is refused.";

    private readonly ITapClaimStore _store;
    private readonly IReadOnlyList<DesignatedSelector> _designated;

    public TapChannelIngressAdapter(
        ITapClaimStore store,
        IReadOnlyList<DesignatedSelector> designatedSelectors)
    {
        ArgumentNullException.ThrowIfNull(store);
        ArgumentNullException.ThrowIfNull(designatedSelectors);
        _store = store;
        _designated = designatedSelectors;
    }

    /// <summary>
    /// Ingests one tap event and returns its claim. The optional
    /// <paramref name="interpretation"/> is recorded separately and labeled —
    /// it never alters the verbatim.
    /// </summary>
    public TapClaim Ingest(TapEvent ev, string? interpretation = null)
    {
        ArgumentNullException.ThrowIfNull(ev);

        var claimedAt = DateTimeOffset.UtcNow;
        var verbatim = ev.VerbatimText;

        // 1. Provenance first: no anonymous taps. Missing fields → declined.
        var missing = ev.MissingProvenance().ToList();
        if (missing.Count > 0)
        {
            return Store(new TapClaim
            {
                ClaimId = ClaimIdFor(ev, "declined"),
                Event = ev,
                Disposition = TapDisposition.Declined,
                Verbatim = verbatim,
                Interpretation = interpretation,
                DeclineRule = $"{RuleProvenance} Missing: {string.Join(", ", missing)}.",
                RecordReference = RecordReferenceFor(ev, "declined"),
                ClaimedAtUtc = claimedAt,
            });
        }

        // 2. Single-use: a second presentation of the same key is a duplicate.
        //    Zero state change — the existing claim stays authoritative and
        //    the duplicate cites it.
        if (_store.TryGetBySingleUseKey(ev.SingleUseKey, out var existing) && existing is not null)
        {
            return Store(new TapClaim
            {
                ClaimId = ClaimIdFor(ev, "dup"),
                Event = ev,
                Disposition = TapDisposition.Duplicate,
                Verbatim = verbatim,
                Interpretation = interpretation,
                DuplicateOfClaimId = existing.ClaimId,
                RecordReference = RecordReferenceFor(ev, "dup"),
                ClaimedAtUtc = claimedAt,
            });
        }

        // 3. Designation: only an explicitly-designated authorization selector
        //    transitions state — and only when the verbatim matches the
        //    designated label byte-for-byte.
        var selector = _designated.FirstOrDefault(s =>
            string.Equals(s.SelectorKey, ev.SingleUseKey, StringComparison.Ordinal));

        if (selector is not null)
        {
            if (!string.Equals(verbatim, selector.DesignatedLabel, StringComparison.Ordinal))
            {
                return Store(new TapClaim
                {
                    ClaimId = ClaimIdFor(ev, "declined"),
                    Event = ev,
                    Disposition = TapDisposition.Declined,
                    Verbatim = verbatim,
                    Interpretation = interpretation,
                    DeclineRule = RuleDesignationMismatch,
                    RecordReference = RecordReferenceFor(ev, "declined"),
                    ClaimedAtUtc = claimedAt,
                });
            }

            var granted = new TapClaim
            {
                ClaimId = ClaimIdFor(ev, "consumed"),
                Event = ev,
                Disposition = TapDisposition.Consumed,
                Verbatim = verbatim,
                Interpretation = interpretation,
                Transition = new StateTransition
                {
                    Kind = "AuthorizationGranted",
                    SliceName = selector.SliceName,
                },
                RecordReference = RecordReferenceFor(ev, "consumed"),
                ClaimedAtUtc = claimedAt,
            };

            // The request is formed FROM the consumed designated tap —
            // the single construction path; authority is never manufactured.
            var request = AuthorizationRequest.FromDesignatedTap(granted, selector);
            granted = granted with
            {
                Transition = granted.Transition! with { Authorization = request },
            };

            return Store(granted);
        }

        // 4. Non-designated taps are interaction/selection: recorded, never
        //    transitioning authorization state — even when the label resembles
        //    an authorization.
        return Store(new TapClaim
        {
            ClaimId = ClaimIdFor(ev, "consumed"),
            Event = ev,
            Disposition = TapDisposition.Consumed,
            Verbatim = verbatim,
            Interpretation = interpretation,
            Transition = new StateTransition { Kind = "InteractionRecorded" },
            RecordReference = RecordReferenceFor(ev, "consumed"),
            ClaimedAtUtc = claimedAt,
        });
    }

    /// <summary>AC6: the audit trail — what happened to tap X.</summary>
    public TapClaim? Query(string claimId) =>
        _store.TryGet(claimId, out var claim) ? claim : null;

    public IReadOnlyList<TapClaim> AuditTrail() => _store.GetAll();

    private TapClaim Store(TapClaim claim)
    {
        // Claim ids are unique per (key, outcome); a duplicate presentation
        // gets its own "-dup" id so the audit trail records every tap.
        var candidate = claim;
        var n = 2;
        while (!_store.TryAdd(candidate))
        {
            candidate = candidate with { ClaimId = $"{claim.ClaimId}-{n}" };
            n++;
        }

        return candidate;
    }

    private static string ClaimIdFor(TapEvent ev, string outcome)
    {
        var key = ev.SingleUseKey.Replace(":", "-", StringComparison.Ordinal);
        return $"tapclaim-{ev.Channel.ToString().ToLowerInvariant()}-{key}-{outcome}";
    }

    private static string RecordReferenceFor(TapEvent ev, string outcome) =>
        $"missions/MINIACTUATION-PROPOSAL/SLICE-ii-CLAIMS/{ClaimIdFor(ev, outcome)}.md";
}
