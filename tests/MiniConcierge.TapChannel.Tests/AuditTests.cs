// AC6: the audit trail answers "what happened to tap X" for every X:
// disposition + record reference.

using Xunit;

namespace MiniConcierge.TapChannel.Tests;

public sealed class AuditTests
{
    [Fact]
    public void Query_ReturnsDisposition_AndRecordReference()
    {
        var adapter = TestFixtures.Adapter();

        var claim = adapter.Ingest(TestFixtures.WidgetTap());

        var found = adapter.Query(claim.ClaimId);
        Assert.NotNull(found);
        Assert.Equal(TapDisposition.Consumed, found.Disposition);
        Assert.Contains("SLICE-ii-CLAIMS", found.RecordReference, StringComparison.Ordinal);
        Assert.Contains(claim.ClaimId, found.RecordReference, StringComparison.Ordinal);
    }

    [Fact]
    public void Query_UnknownId_ReturnsNull()
    {
        var adapter = TestFixtures.Adapter();

        Assert.Null(adapter.Query("tapclaim-nonexistent"));
    }

    [Fact]
    public void AuditTrail_CoversEveryDisposition()
    {
        var selector = TestFixtures.DesignatedSliceIiAuth();
        var adapter = TestFixtures.Adapter(designated: [selector]);

        var consumed = adapter.Ingest(TestFixtures.WidgetTap()); // designated → granted
        var duplicate = adapter.Ingest(TestFixtures.WidgetTap()); // dup
        var declined = adapter.Ingest(TestFixtures.WidgetTap(chatId: "")); // declined

        var trail = adapter.AuditTrail();

        Assert.Contains(trail, c => c.ClaimId == consumed.ClaimId && c.Disposition == TapDisposition.Consumed);
        Assert.Contains(trail, c => c.ClaimId == duplicate.ClaimId && c.Disposition == TapDisposition.Duplicate);
        Assert.Contains(trail, c => c.ClaimId == declined.ClaimId && c.Disposition == TapDisposition.Declined);

        // The duplicate cites the existing record; the decline cites the rule.
        var dupEntry = trail.Single(c => c.ClaimId == duplicate.ClaimId);
        Assert.Equal(consumed.ClaimId, dupEntry.DuplicateOfClaimId);
        var declinedEntry = trail.Single(c => c.ClaimId == declined.ClaimId);
        Assert.NotNull(declinedEntry.DeclineRule);
    }

    [Fact]
    public void RecordReference_MirrorsMissionDirLayout()
    {
        var adapter = TestFixtures.Adapter();

        var claim = adapter.Ingest(TestFixtures.EmailApproval());

        Assert.StartsWith(
            "missions/MINIACTUATION-PROPOSAL/SLICE-ii-CLAIMS/",
            claim.RecordReference,
            StringComparison.Ordinal);
        Assert.EndsWith(".md", claim.RecordReference, StringComparison.Ordinal);
    }
}
