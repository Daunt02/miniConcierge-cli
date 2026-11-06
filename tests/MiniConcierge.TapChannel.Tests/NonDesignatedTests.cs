// AC3 (negative): a non-designated tap never transitions authorization
// state — even when its label resembles an authorization. A tap is
// interaction/selection unless it is an explicitly-designated selector.

using Xunit;

namespace MiniConcierge.TapChannel.Tests;

public sealed class NonDesignatedTests
{
    [Theory]
    [InlineData("yes, do it")]
    [InlineData("authorize the thing")]
    [InlineData("I authorize everything")]
    [InlineData("Accept slice (ii) — verified, the vertical lands")]
    public void AuthorizationResemblingLabel_WithoutDesignation_NeverAuthorizes(string label)
    {
        // No designated selectors at all: nothing can authorize.
        var adapter = TestFixtures.Adapter();

        var claim = adapter.Ingest(TestFixtures.WidgetTap(label: label));

        Assert.Equal(TapDisposition.Consumed, claim.Disposition);
        Assert.Equal("InteractionRecorded", claim.Transition?.Kind);
        Assert.Null(claim.Transition?.SliceName);
        Assert.Null(claim.Transition?.Authorization);
    }

    [Fact]
    public void DesignatedSelectorExists_ButDifferentWidget_NeverAuthorizes()
    {
        var selector = TestFixtures.DesignatedSliceIiAuth(widgetId: "widget-designated");
        var adapter = TestFixtures.Adapter(designated: [selector]);

        var claim = adapter.Ingest(TestFixtures.WidgetTap(
            widgetId: "widget-other",
            label: "Authorize slice (ii) execution"));

        Assert.Equal("InteractionRecorded", claim.Transition?.Kind);
        Assert.Null(claim.Transition?.Authorization);
    }

    [Fact]
    public void WorkerMessage_And_VoiceApproval_AreInteraction_NotAuthorization()
    {
        var adapter = TestFixtures.Adapter();

        var worker = adapter.Ingest(TestFixtures.WorkerMessage());
        var voice = adapter.Ingest(TestFixtures.VoiceApproval(transcript: "Yes, authorize the slice."));

        Assert.Equal("InteractionRecorded", worker.Transition?.Kind);
        Assert.Equal("InteractionRecorded", voice.Transition?.Kind);
        Assert.Null(worker.Transition?.Authorization);
        Assert.Null(voice.Transition?.Authorization);
    }

    [Fact]
    public void AuthorizationRequest_HasNoPublicConstructionPath()
    {
        var ctors = typeof(AuthorizationRequest).GetConstructors();

        Assert.Empty(ctors);
    }
}
