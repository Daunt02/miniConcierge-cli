using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Endpoints;
using MiniConcierge.Api.Models;
using Xunit;

namespace MiniConcierge.Api.Tests;

/// <summary>
/// FIX-001-S1 integration tests. Real local PostgreSQL (database
/// <c>miniconcierge_fix001_test</c>) — no mocks, no Testcontainers. The test
/// fixture truncates <c>missions</c> + the authority tables before each test
/// and never touches the development database <c>miniconcierge_fix001</c>.
///
/// R4: every mission call carries a session (the session middleware 401s
/// otherwise). The fixture bootstraps one dev session per test and sets the
/// Authorization header on the shared client.
/// </summary>
public sealed class MissionApiTests : IAsyncLifetime
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    private readonly WebApplicationFactory<Program> _factory;
    private readonly HttpClient _client;

    public MissionApiTests()
    {
        // The API resolves its connection string from the process environment
        // (see Program.cs). Point this test run at the test database.
        Environment.SetEnvironmentVariable("PGDATABASE", "miniconcierge_fix001_test");
        Environment.SetEnvironmentVariable("MINICONCIERGE_API_CONNECTION", null);
        // R4: the signing key must exist at startup (fail-fast) and the dev
        // bootstrap must be on for the fixture to mint a session.
        Environment.SetEnvironmentVariable("MINIGOVERN_ED25519_PRIVATE_KEY", GrantSigningTests.TestSeedBase64);
        Environment.SetEnvironmentVariable("MINIGOVERN_KEY_FILE", null);
        Environment.SetEnvironmentVariable("MINIGOVERN_DEV_BOOTSTRAP", "true");
        _factory = new WebApplicationFactory<Program>();
        _client = _factory.CreateClient();
    }

    public async Task InitializeAsync()
    {
        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        await db.Database.ExecuteSqlRawAsync(
            "TRUNCATE TABLE ledger_entries, outbox_rows, authorization_grants, " +
            "authorization_requests, policies, principals, missions");

        // R4: mint one dev session and authenticate the shared client.
        var token = await BootstrapSessionAsync(_client);
        _client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
    }

    /// <summary>Mints a dev-bootstrap session and returns its bearer token.</summary>
    internal static async Task<string> BootstrapSessionAsync(HttpClient client)
    {
        var response = await client.PostAsJsonAsync(
            "/api/v2/auth/sessions",
            new { displayName = "s1-test", tenantId = "tenant-a", roles = new[] { "requester" } });
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        var created = JsonSerializer.Deserialize<CreateSessionResponse>(
            await response.Content.ReadAsStringAsync(), JsonOptions)!;
        return created.SessionToken;
    }

    public Task DisposeAsync()
    {
        _client.Dispose();
        _factory.Dispose();
        return Task.CompletedTask;
    }

    [Fact]
    public async Task Post_Then_Get_ReturnsIdenticalPayload()
    {
        var post = await _client.PostAsJsonAsync(
            "/missions",
            new { objective = "Prove the FIX-001-S1 round-trip", scope = "S1", acceptanceCriteria = "AC1-AC8" });
        Assert.Equal(HttpStatusCode.Created, post.StatusCode);
        var createdBody = await post.Content.ReadAsStringAsync();
        var created = JsonSerializer.Deserialize<MissionResponse>(createdBody, JsonOptions)!;

        var get = await _client.GetAsync($"/missions/{created.Id}");
        Assert.Equal(HttpStatusCode.OK, get.StatusCode);
        var gotBody = await get.Content.ReadAsStringAsync();

        Assert.Equal(Sha256(createdBody), Sha256(gotBody));
        var got = JsonSerializer.Deserialize<MissionResponse>(gotBody, JsonOptions)!;
        Assert.Equal("Created", got.Status);
        Assert.Equal("Prove the FIX-001-S1 round-trip", got.Objective);
    }

    [Fact]
    public async Task List_ContainsCreatedMission()
    {
        var post = await _client.PostAsJsonAsync(
            "/missions", new { objective = "List me" });
        var created = JsonSerializer.Deserialize<MissionResponse>(
            await post.Content.ReadAsStringAsync(), JsonOptions)!;

        var list = await _client.GetFromJsonAsync<List<MissionResponse>>("/missions", JsonOptions);
        Assert.Contains(list!, m => m.Id == created.Id);
    }

    [Fact]
    public async Task DuplicateIdempotencyKey_CreatesOneRow()
    {
        var request = new HttpRequestMessage(HttpMethod.Post, "/missions")
        {
            Content = JsonContent.Create(new { objective = "Idempotent mission" }),
        };
        request.Headers.Add("Idempotency-Key", "test-key-001");

        var first = await _client.SendAsync(request);
        Assert.Equal(HttpStatusCode.Created, first.StatusCode);
        var firstBody = await first.Content.ReadAsStringAsync();
        var firstMission = JsonSerializer.Deserialize<MissionResponse>(firstBody, JsonOptions)!;

        var retry = new HttpRequestMessage(HttpMethod.Post, "/missions")
        {
            Content = JsonContent.Create(new { objective = "Idempotent mission" }),
        };
        retry.Headers.Add("Idempotency-Key", "test-key-001");
        var second = await _client.SendAsync(retry);
        Assert.Equal(HttpStatusCode.Created, second.StatusCode);
        var secondMission = JsonSerializer.Deserialize<MissionResponse>(
            await second.Content.ReadAsStringAsync(), JsonOptions)!;

        Assert.Equal(firstMission.Id, secondMission.Id);

        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        Assert.Equal(1, await db.Missions.CountAsync(m => m.IdempotencyKey == "test-key-001"));
    }

    [Fact]
    public async Task Get_UnknownId_Returns404()
    {
        var response = await _client.GetAsync($"/missions/{Guid.NewGuid()}");
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Post_MissingObjective_Returns400()
    {
        var response = await _client.PostAsJsonAsync("/missions", new { scope = "no objective" });
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task RestartSurvival_NewHostReadsSameMission()
    {
        // Simulate an API restart: dispose the first host entirely and boot
        // a second one against the same PostgreSQL database. R4: each host's
        // client authenticates with its own session (sessions are DB rows,
        // so a session minted on one host is valid on the other).
        string createdBody;
        Guid id;
        using (var factory1 = new WebApplicationFactory<Program>())
        {
            var client1 = factory1.CreateClient();
            var token1 = await BootstrapSessionAsync(_client);
            client1.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token1);
            var post = await client1.PostAsJsonAsync(
                "/missions", new { objective = "Survive a restart" });
            Assert.Equal(HttpStatusCode.Created, post.StatusCode);
            createdBody = await post.Content.ReadAsStringAsync();
            id = JsonSerializer.Deserialize<MissionResponse>(createdBody, JsonOptions)!.Id;
        }

        using var factory2 = new WebApplicationFactory<Program>();
        var client2 = factory2.CreateClient();
        var token2 = await BootstrapSessionAsync(_client);
        client2.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token2);
        var get = await client2.GetAsync($"/missions/{id}");
        Assert.Equal(HttpStatusCode.OK, get.StatusCode);
        Assert.Equal(Sha256(createdBody), Sha256(await get.Content.ReadAsStringAsync()));
    }

    private static string Sha256(string text) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text)));
}
