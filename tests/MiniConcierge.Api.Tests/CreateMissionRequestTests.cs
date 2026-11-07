using MiniConcierge.Api.Models;
using Xunit;

namespace MiniConcierge.Api.Tests;

/// <summary>Unit tests for request validation (no database, no HTTP).</summary>
public sealed class CreateMissionRequestTests
{
    [Fact]
    public void Validate_ValidRequest_ReturnsNull()
    {
        var request = new CreateMissionRequest("Do the thing", "S1", "Done when green");
        Assert.Null(request.Validate());
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("   ")]
    public void Validate_MissingObjective_ReturnsError(string? objective)
    {
        var request = new CreateMissionRequest(objective, null, null);
        Assert.NotNull(request.Validate());
    }

    [Fact]
    public void Validate_TooLongObjective_ReturnsError()
    {
        var request = new CreateMissionRequest(new string('x', 2001), null, null);
        Assert.NotNull(request.Validate());
    }

    [Fact]
    public void Validate_TooLongScope_ReturnsError()
    {
        var request = new CreateMissionRequest("ok", new string('x', 8001), null);
        Assert.NotNull(request.Validate());
    }
}
