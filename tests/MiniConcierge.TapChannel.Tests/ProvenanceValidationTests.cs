// AC5: a tap with missing or forged provenance is declined and recorded
// as declined — with the rule cited. Nothing is inferred.

using Xunit;

namespace MiniConcierge.TapChannel.Tests;

public sealed class ProvenanceValidationTests
{
    [Fact]
    public void MissingChatId_IsDeclined()
    {
        var adapter = TestFixtures.Adapter();
        var tap = TestFixtures.WidgetTap(chatId: "");

        var claim = adapter.Ingest(tap);

        Assert.Equal(TapDisposition.Declined, claim.Disposition);
        Assert.Contains("PROVENANCE", claim.DeclineRule, StringComparison.Ordinal);
        Assert.Contains("ChatId", claim.DeclineRule, StringComparison.Ordinal);
        Assert.Null(claim.Transition);
    }

    [Fact]
    public void EmptyVerbatim_IsDeclined()
    {
        var adapter = TestFixtures.Adapter();

        var claim = adapter.Ingest(TestFixtures.WidgetTap(label: ""));

        Assert.Equal(TapDisposition.Declined, claim.Disposition);
        Assert.Contains("PROVENANCE", claim.DeclineRule, StringComparison.Ordinal);
    }

    [Fact]
    public void DefaultTimestamp_IsDeclined()
    {
        var adapter = TestFixtures.Adapter();
        var tap = TestFixtures.WidgetTap() with { TimestampUtc = default };

        var claim = adapter.Ingest(tap);

        Assert.Equal(TapDisposition.Declined, claim.Disposition);
        Assert.Contains("TimestampUtc", claim.DeclineRule, StringComparison.Ordinal);
    }

    [Fact]
    public void WorkerMessage_MissingMessageId_IsDeclined()
    {
        var adapter = TestFixtures.Adapter();
        var msg = TestFixtures.WorkerMessage(messageId: "");

        var claim = adapter.Ingest(msg);

        Assert.Equal(TapDisposition.Declined, claim.Disposition);
        Assert.Contains("MessageId", claim.DeclineRule, StringComparison.Ordinal);
    }

    [Fact]
    public void EmailApproval_MissingSender_IsDeclined()
    {
        var adapter = TestFixtures.Adapter();
        var email = TestFixtures.EmailApproval(sender: "   ");

        var claim = adapter.Ingest(email);

        Assert.Equal(TapDisposition.Declined, claim.Disposition);
    }

    [Fact]
    public void DeclinedTap_IsStillRecorded_ForTheAuditTrail()
    {
        var adapter = TestFixtures.Adapter();
        var tap = TestFixtures.WidgetTap(chatId: "");

        var claim = adapter.Ingest(tap);

        Assert.Equal(TapDisposition.Declined, claim.Disposition);
        var found = adapter.Query(claim.ClaimId);
        Assert.NotNull(found);
        Assert.Equal(TapDisposition.Declined, found.Disposition);
    }

    [Fact]
    public void DeclinedTap_DoesNotConsumeTheSingleUseKey()
    {
        var adapter = TestFixtures.Adapter();

        var bad = adapter.Ingest(TestFixtures.WidgetTap(chatId: ""));
        Assert.Equal(TapDisposition.Declined, bad.Disposition);

        // A later well-formed tap on the same widget is judged on its own
        // merits — the declined presentation consumed nothing.
        var good = adapter.Ingest(TestFixtures.WidgetTap());
        Assert.Equal(TapDisposition.Consumed, good.Disposition);
    }
}
