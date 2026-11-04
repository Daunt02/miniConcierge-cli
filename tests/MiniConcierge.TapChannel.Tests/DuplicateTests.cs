// AC2: the same widget tapped twice — the second is a duplicate, effects
// zero state change, and the answer cites the existing record.
// The sibling-session sweep: two adapter instances sharing one store.

using Xunit;

namespace MiniConcierge.TapChannel.Tests;

public sealed class DuplicateTests
{
    [Fact]
    public void SameWidgetTappedTwice_SecondIsDuplicate_CitingExistingClaim()
    {
        var adapter = TestFixtures.Adapter();
        var tap = TestFixtures.WidgetTap();

        var first = adapter.Ingest(tap);
        var second = adapter.Ingest(tap);

        Assert.Equal(TapDisposition.Consumed, first.Disposition);
        Assert.Equal(TapDisposition.Duplicate, second.Disposition);
        Assert.Equal(first.ClaimId, second.DuplicateOfClaimId);
        Assert.Null(second.Transition);
        Assert.Equal(first.Verbatim, second.Verbatim);
    }

    [Fact]
    public void Duplicate_EffectsZeroStateChange_SingleUseMappingUntouched()
    {
        var store = new InMemoryTapClaimStore();
        var adapter = TestFixtures.Adapter(store);
        var tap = TestFixtures.WidgetTap();

        var first = adapter.Ingest(tap);
        adapter.Ingest(tap);
        adapter.Ingest(tap);

        // The single-use key still resolves to the ORIGINAL claim.
        Assert.True(store.TryGetBySingleUseKey(tap.SingleUseKey, out var live));
        Assert.Equal(first.ClaimId, live!.ClaimId);

        // The audit trail records every tap (including duplicates) —
        // recording the duplicate is not a state change.
        Assert.Equal(3, store.GetAll().Count);
        Assert.Single(store.GetAll(), c => c.Disposition == TapDisposition.Consumed);
    }

    [Fact]
    public void SiblingSession_TwoAdaptersSharingOneStore_SecondDetectsFirstsClaim()
    {
        var shared = new InMemoryTapClaimStore();
        var laneA = TestFixtures.Adapter(shared);
        var laneB = TestFixtures.Adapter(shared);
        var tap = TestFixtures.WidgetTap();

        var fromA = laneA.Ingest(tap);
        var fromB = laneB.Ingest(tap);

        Assert.Equal(TapDisposition.Consumed, fromA.Disposition);
        Assert.Equal(TapDisposition.Duplicate, fromB.Disposition);
        Assert.Equal(fromA.ClaimId, fromB.DuplicateOfClaimId);
    }

    [Fact]
    public void Duplicate_DoesNotReconsumeDesignatedAuthorization()
    {
        var selector = TestFixtures.DesignatedSliceIiAuth();
        var adapter = TestFixtures.Adapter(designated: [selector]);
        var tap = TestFixtures.WidgetTap();

        var first = adapter.Ingest(tap);
        var second = adapter.Ingest(tap);

        Assert.Equal("AuthorizationGranted", first.Transition?.Kind);
        Assert.NotNull(first.Transition?.Authorization);
        Assert.Equal(TapDisposition.Duplicate, second.Disposition);
        Assert.Null(second.Transition?.Authorization);
    }
}
