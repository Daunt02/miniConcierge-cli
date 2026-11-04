// D2: the file-backed claim store mirrors the mission-dir record layout —
// one record file per claim, named by claim id — and writes only within
// its own root. The reference model never touches real mission dirs.

using System.Text.Json;
using Xunit;

namespace MiniConcierge.TapChannel.Tests;

public sealed class FileStoreTests : IDisposable
{
    private readonly string _scratch;

    public FileStoreTests()
    {
        // Repo-local test scratch: under the test assembly output, never a
        // real mission dir.
        _scratch = Path.Combine(
            AppContext.BaseDirectory, "scratch", $"claims-{Guid.NewGuid():N}");
        Directory.CreateDirectory(_scratch);
    }

    public void Dispose()
    {
        if (Directory.Exists(_scratch))
        {
            Directory.Delete(_scratch, recursive: true);
        }
    }

    [Fact]
    public void Ingest_WritesOneFilePerClaim_NamedByClaimId()
    {
        var store = new FileTapClaimStore(_scratch);
        var adapter = TestFixtures.Adapter(store);

        var claim = adapter.Ingest(TestFixtures.WidgetTap());

        var files = Directory.GetFiles(_scratch, "*.json");
        Assert.Single(files);
        Assert.Equal(claim.ClaimId + ".json", Path.GetFileName(files[0]));
    }

    [Fact]
    public void ClaimFile_ParsesAsJson_WithClaimId_AndVerbatim()
    {
        var store = new FileTapClaimStore(_scratch);
        var adapter = TestFixtures.Adapter(store);

        var claim = adapter.Ingest(TestFixtures.WidgetTap(label: "Ünïcödé label ✅"));

        var json = File.ReadAllText(Path.Combine(_scratch, claim.ClaimId + ".json"));
        Assert.Contains(claim.ClaimId, json, StringComparison.Ordinal);
        // System.Text.Json escapes non-ASCII in the raw text; the value
        // round-trips byte-for-byte through deserialization.
        using var doc = JsonDocument.Parse(json);
        Assert.Equal("Ünïcödé label ✅", doc.RootElement.GetProperty("Verbatim").GetString());
    }

    [Fact]
    public void SecondAdapterInstance_LoadsFirstsClaims_FromDisk()
    {
        var storeA = new FileTapClaimStore(_scratch);
        var laneA = TestFixtures.Adapter(storeA);
        var tap = TestFixtures.WidgetTap();

        var fromA = laneA.Ingest(tap);

        // A new instance over the same directory sees the first lane's claim:
        // the file-backed sibling-session sweep.
        var storeB = FileTapClaimStore.LoadFromDirectory(_scratch);
        var laneB = TestFixtures.Adapter(storeB);
        var fromB = laneB.Ingest(tap);

        Assert.Equal(TapDisposition.Duplicate, fromB.Disposition);
        Assert.Equal(fromA.ClaimId, fromB.DuplicateOfClaimId);
    }

    [Fact]
    public void Store_WritesNothing_OutsideItsRoot()
    {
        var store = new FileTapClaimStore(_scratch);
        var adapter = TestFixtures.Adapter(store);

        adapter.Ingest(TestFixtures.WidgetTap());
        adapter.Ingest(TestFixtures.EmailApproval());
        adapter.Ingest(TestFixtures.VoiceApproval());

        var allFiles = Directory.GetFiles(_scratch, "*.json", SearchOption.AllDirectories);
        Assert.Equal(3, allFiles.Length);
        Assert.All(allFiles, f => Assert.StartsWith(
            Path.GetFullPath(_scratch) + Path.DirectorySeparatorChar,
            Path.GetFullPath(f),
            StringComparison.Ordinal));
    }

    [Fact]
    public void AllFourChannels_RoundTrip_ThroughDisk()
    {
        var store = new FileTapClaimStore(_scratch);
        var adapter = TestFixtures.Adapter(store);

        var claims = new[]
        {
            adapter.Ingest(TestFixtures.WidgetTap()),
            adapter.Ingest(TestFixtures.WorkerMessage()),
            adapter.Ingest(TestFixtures.EmailApproval()),
            adapter.Ingest(TestFixtures.VoiceApproval()),
        };

        var reloaded = FileTapClaimStore.LoadFromDirectory(_scratch);

        foreach (var claim in claims)
        {
            Assert.True(reloaded.TryGet(claim.ClaimId, out var back));
            Assert.Equal(claim.Disposition, back!.Disposition);
            Assert.Equal(claim.Verbatim, back.Verbatim);
            Assert.Equal(claim.Event.Channel, back.Event.Channel);
        }
    }
}
