// AC4: a designated authorization tap transitions exactly the slice it
// named. Underspecified, blanket, or mismatched labels are refused.

using Xunit;

namespace MiniConcierge.TapChannel.Tests;

public sealed class DesignatedTests
{
    [Fact]
    public void DesignatedTap_AuthorizesExactlyTheNamedSlice()
    {
        var selector = TestFixtures.DesignatedSliceIiAuth();
        var adapter = TestFixtures.Adapter(designated: [selector]);

        TapClaim claim = adapter.Ingest(TestFixtures.WidgetTap());

        Assert.Equal(TapDisposition.Consumed, claim.Disposition);
        Assert.Equal("AuthorizationGranted", claim.Transition?.Kind);
        Assert.Equal("slice (ii)", claim.Transition?.SliceName);

        var request = claim.Transition?.Authorization;
        Assert.NotNull(request);
        Assert.Equal("slice (ii)", request.SliceName);
        Assert.Equal(selector.Bounds, request.Bounds);
        Assert.Equal("widgettap:widget-015150e8-302c-4333-a96d-f38779e4b07c", request.SingleUseGrant);
        Assert.Equal("Authorize slice (ii) execution", request.VerbatimLabel);
    }

    [Fact]
    public void DesignatedSelector_WrongVerbatimLabel_IsDeclined()
    {
        var selector = TestFixtures.DesignatedSliceIiAuth(label: "Authorize slice (ii) execution");
        var adapter = TestFixtures.Adapter(designated: [selector]);

        // Same widget, but the label drifted — forged or stale presentation.
        var claim = adapter.Ingest(TestFixtures.WidgetTap(label: "Authorize slice (ii) execution!!"));

        Assert.Equal(TapDisposition.Declined, claim.Disposition);
        Assert.Contains("DESIGNATION", claim.DeclineRule, StringComparison.Ordinal);
        Assert.Null(claim.Transition?.Authorization);
    }

    [Theory]
    [InlineData("Authorize")]
    [InlineData("Authorize everything")]
    [InlineData("")]
    public void BlanketOrEmptyLabel_IsDeclined(string label)
    {
        var selector = TestFixtures.DesignatedSliceIiAuth();
        var adapter = TestFixtures.Adapter(designated: [selector]);

        var tap = TestFixtures.WidgetTap(label: label);
        var claim = adapter.Ingest(tap);

        // Empty verbatim fails provenance first; the rest fail designation.
        Assert.Equal(TapDisposition.Declined, claim.Disposition);
        Assert.Null(claim.Transition?.Authorization);
    }

    [Fact]
    public void DesignatedTap_FormsRequest_NamingExactBounds_AndSingleUseGrant()
    {
        var selector = TestFixtures.DesignatedSliceIiAuth();
        var adapter = TestFixtures.Adapter(designated: [selector]);

        TapClaim claim = adapter.Ingest(TestFixtures.WidgetTap());
        var request = claim.Transition?.Authorization;
        Assert.NotNull(request);

        // One tap, one bounded slice: the grant is the consumed single-use key.
        Assert.Equal(claim.Event.SingleUseKey, request.SingleUseGrant);
        Assert.False(string.IsNullOrWhiteSpace(request.Bounds));
    }

    [Fact]
    public void DesignationMismatch_DoesNotConsumeTheSingleUseKey()
    {
        var selector = TestFixtures.DesignatedSliceIiAuth();
        var adapter = TestFixtures.Adapter(designated: [selector]);

        // Forged presentation first: declined, consumes nothing.
        var forged = adapter.Ingest(TestFixtures.WidgetTap(label: "Authorize slice (ii) execution!!"));
        Assert.Equal(TapDisposition.Declined, forged.Disposition);

        // The genuine tap afterwards is judged on its own merits.
        var genuine = adapter.Ingest(TestFixtures.WidgetTap());
        Assert.Equal(TapDisposition.Consumed, genuine.Disposition);
        Assert.Equal("AuthorizationGranted", genuine.Transition?.Kind);
    }
}
