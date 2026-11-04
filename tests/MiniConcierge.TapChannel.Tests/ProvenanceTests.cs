// AC1: a tap produces a TapClaim carrying complete provenance; the verbatim
// label is preserved byte-for-byte.

using Xunit;

namespace MiniConcierge.TapChannel.Tests;

public sealed class ProvenanceTests
{
    [Fact]
    public void WidgetTap_ProducesClaimWithCompleteProvenance()
    {
        var adapter = TestFixtures.Adapter();
        var tap = TestFixtures.WidgetTap();

        var claim = adapter.Ingest(tap);

        Assert.Equal(TapDisposition.Consumed, claim.Disposition);
        var evt = Assert.IsType<WidgetTapEvent>(claim.Event);
        Assert.Equal("b34c3118-e21f-4a39-9876-790fe78e6ab0", evt.ChatId);
        Assert.Equal("widget-015150e8-302c-4333-a96d-f38779e4b07c", evt.WidgetId);
        Assert.Equal("benjamin", evt.UserIdentity);
        Assert.Equal(IngressChannel.WidgetTap, evt.Channel);
    }

    [Theory]
    [InlineData("Authorize slice (ii) execution")]
    [InlineData("  padded label with trailing space ")]
    [InlineData("Ünïcödé — em dash, «quotes», emoji ✅")]
    [InlineData("line1\nline2\ttab")]
    public void Verbatim_IsPreservedByteForByte(string label)
    {
        var adapter = TestFixtures.Adapter();

        var claim = adapter.Ingest(TestFixtures.WidgetTap(label: label));

        Assert.Equal(label, claim.Verbatim);
        Assert.True(
            string.Equals(label, claim.Verbatim, StringComparison.Ordinal),
            "Verbatim must match byte-for-byte (ordinal).");
    }

    [Fact]
    public void Interpretation_IsRecordedSeparately_AndNeverMergesIntoVerbatim()
    {
        var adapter = TestFixtures.Adapter();
        const string label = "Accept the slice";

        var claim = adapter.Ingest(
            TestFixtures.WidgetTap(label: label),
            interpretation: "INTERPRETATION: user accepted the slice as reviewed.");

        Assert.Equal(label, claim.Verbatim);
        Assert.Equal(
            "INTERPRETATION: user accepted the slice as reviewed.",
            claim.Interpretation);
        Assert.DoesNotContain("INTERPRETATION", claim.Verbatim, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData(IngressChannel.WorkerMessage)]
    [InlineData(IngressChannel.EmailApproval)]
    [InlineData(IngressChannel.VoiceApproval)]
    public void AllIngressChannels_CarryTheirProvenance(IngressChannel channel)
    {
        var adapter = TestFixtures.Adapter();

        TapEvent ev = channel switch
        {
            IngressChannel.WorkerMessage => TestFixtures.WorkerMessage(),
            IngressChannel.EmailApproval => TestFixtures.EmailApproval(),
            IngressChannel.VoiceApproval => TestFixtures.VoiceApproval(),
            _ => throw new InvalidOperationException("Unexpected channel."),
        };

        var claim = adapter.Ingest(ev);

        Assert.Equal(TapDisposition.Consumed, claim.Disposition);
        Assert.Equal(channel, claim.Event.Channel);
        Assert.False(string.IsNullOrWhiteSpace(claim.Event.Identity));
        Assert.False(string.IsNullOrWhiteSpace(claim.Event.SingleUseKey));
    }
}
