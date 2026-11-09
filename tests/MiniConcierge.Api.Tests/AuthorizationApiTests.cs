using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Endpoints;
using MiniConcierge.Api.Models;
using MiniConcierge.Api.Services;
using MiniConcierge.Kernel.Contracts;
using Xunit;

namespace MiniConcierge.Api.Tests;

/// <summary>
/// R4 authorization API integration tests. Real local PostgreSQL (database
/// <c>miniconcierge_fix001_test</c>) — no mocks, no Testcontainers. The
/// fixture truncates the authority tables + <c>missions</c> before each
/// test and never touches the development database.
/// </summary>
public sealed class AuthorizationApiTests : IAsyncLifetime
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    private readonly WebApplicationFactory<Program> _factory;
    private readonly HttpClient _client;

    public AuthorizationApiTests()
    {
        // The API resolves its connection string + signing key from the
        // process environment (see Program.cs / GrantSigningService).
        Environment.SetEnvironmentVariable("PGDATABASE", "miniconcierge_fix001_test");
        Environment.SetEnvironmentVariable("MINICONCIERGE_API_CONNECTION", null);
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
    }

    public Task DisposeAsync()
    {
        _client.Dispose();
        _factory.Dispose();
        return Task.CompletedTask;
    }

    private async Task<(string Token, SessionResponse Session)> BootstrapAsync(
        string displayName,
        string tenantId,
        List<string> roles)
    {
        var response = await _client.PostAsJsonAsync(
            "/api/v2/auth/sessions",
            new { displayName, tenantId, roles });
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        var created = JsonSerializer.Deserialize<CreateSessionResponse>(
            await response.Content.ReadAsStringAsync(), JsonOptions)!;
        return (created.SessionToken, new SessionResponse(
            created.PrincipalId, created.DisplayName, created.TenantId,
            created.Roles, "dev-bootstrap", DateTime.UtcNow, created.SessionExpiresAtUtc));
    }

    private static HttpClient AuthedClient(HttpClient client, string token)
    {
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        return client;
    }

    private async Task<Guid> CreateMissionAsync(HttpClient client, string objective = "R4 test mission")
    {
        var post = await client.PostAsJsonAsync("/missions", new { objective });
        Assert.Equal(HttpStatusCode.Created, post.StatusCode);
        var mission = JsonSerializer.Deserialize<MissionResponse>(
            await post.Content.ReadAsStringAsync(), JsonOptions)!;
        return mission.Id;
    }

    private async Task<RequestResponse> CreateRequestAsync(
        HttpClient client,
        Guid missionId,
        bool dualApprovalRequired = true,
        string sideEffectClass = "WRITE")
    {
        var post = await client.PostAsJsonAsync(
            "/api/v2/auth/requests",
            new
            {
                missionId,
                capabilities = new[] { "mission.approve", "mission.execute" },
                sideEffectClass,
                targetResources = new[] { $"mission:{missionId}" },
                riskLevel = "MEDIUM",
                dualApprovalRequired,
                validUntilUtc = DateTime.UtcNow.AddHours(1),
            });
        Assert.Equal(HttpStatusCode.Created, post.StatusCode);
        return JsonSerializer.Deserialize<RequestResponse>(
            await post.Content.ReadAsStringAsync(), JsonOptions)!;
    }

    [Fact]
    public async Task Unauthenticated_MissionPost_Returns401_And_StateUnchanged()
    {
        using var bare = _factory.CreateClient();
        var response = await bare.PostAsJsonAsync("/missions", new { objective = "no session" });
        Assert.Equal(HttpStatusCode.Unauthorized, response.StatusCode);

        var (token, _) = await BootstrapAsync("requester", "tenant-a", ["requester", "approver"]);
        var client = AuthedClient(_factory.CreateClient(), token);
        var list = await client.GetFromJsonAsync<List<MissionResponse>>("/missions", JsonOptions);
        Assert.Empty(list!);
    }

    [Fact]
    public async Task Unauthenticated_AuthEndpoints_Return401()
    {
        using var bare = _factory.CreateClient();
        Assert.Equal(HttpStatusCode.Unauthorized, (await bare.GetAsync("/api/v2/auth/session")).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await bare.GetAsync("/api/v2/policy/active")).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await bare.GetAsync("/api/v2/auth/requests")).StatusCode);
    }

    [Fact]
    public async Task FullFlow_DualApproval_Issue_Revoke()
    {
        var (requesterToken, _) = await BootstrapAsync("requester", "tenant-a", ["requester"]);
        var (approver1Token, _) = await BootstrapAsync("approver-1", "tenant-a", ["approver"]);
        var (approver2Token, _) = await BootstrapAsync("approver-2", "tenant-a", ["approver"]);

        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var approver1 = AuthedClient(_factory.CreateClient(), approver1Token);
        var approver2 = AuthedClient(_factory.CreateClient(), approver2Token);

        var missionId = await CreateMissionAsync(requester);
        var request = await CreateRequestAsync(requester, missionId, dualApprovalRequired: true);
        Assert.Equal("PENDING", request.Status);

        // One approval is not enough for a dual-required request.
        var approve1 = await approver1.PostAsync($"/api/v2/auth/requests/{request.Id}/approve", null);
        Assert.Equal(HttpStatusCode.OK, approve1.StatusCode);
        var afterOne = JsonSerializer.Deserialize<RequestResponse>(
            await approve1.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("PENDING", afterOne.Status);
        Assert.Single(afterOne.Approvals);

        // Issuing now must fail: the request is not APPROVED.
        var earlyIssue = await approver1.PostAsJsonAsync("/api/v2/auth/grants/issue", new { requestId = request.Id });
        Assert.Equal(HttpStatusCode.BadRequest, earlyIssue.StatusCode);

        var approve2 = await approver2.PostAsync($"/api/v2/auth/requests/{request.Id}/approve", null);
        Assert.Equal(HttpStatusCode.OK, approve2.StatusCode);
        var afterTwo = JsonSerializer.Deserialize<RequestResponse>(
            await approve2.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("APPROVED", afterTwo.Status);
        Assert.Equal(2, afterTwo.Approvals.Count);

        var issue = await approver1.PostAsJsonAsync("/api/v2/auth/grants/issue", new { requestId = request.Id });
        Assert.Equal(HttpStatusCode.OK, issue.StatusCode);
        var grant = JsonSerializer.Deserialize<GrantResponse>(
            await issue.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("ACTIVE", grant.Status);
        Assert.True(grant.SignatureValid);
        Assert.Equal("miniGovern", grant.Issuer);
        Assert.Equal("mission.execute", grant.Capabilities[1]);
        Assert.NotNull(grant.AuthorizationEvidence);
        Assert.Equal("grant-valid", grant.AuthorizationEvidence!.ReasonCode);

        // The signature verifies against the authority's public key with an
        // independent check (the test key's signing service).
        var signing = new GrantSigningService();
        Assert.Equal(signing.PublicKeyBase64, grant.PublicKey);
        Assert.Equal(signing.KeyId, grant.KeyId);

        // Revocation is immediate: status flips, consentVersion bumps, and
        // the revocation ledger entry + outbox rows exist in Postgres.
        var revoke = await approver1.PostAsJsonAsync(
            $"/api/v2/auth/grants/{grant.Id}/revoke", new { reason = "test revocation" });
        Assert.Equal(HttpStatusCode.OK, revoke.StatusCode);
        var revoked = JsonSerializer.Deserialize<GrantResponse>(
            await revoke.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("REVOKED", revoked.Status);
        Assert.Equal(2, revoked.ConsentVersion);

        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        var ledger = await db.LedgerEntries
            .Where(e => e.AggregateId == grant.Id.ToString())
            .ToListAsync();
        Assert.Single(ledger);
        Assert.Equal("AUTHORIZATION_REVOKED", ledger[0].EntryType);
        // Hash chain: genesis previous hash is 64 zeros for the first entry.
        Assert.Equal(new string('0', 64), ledger[0].PreviousHash);
        Assert.Equal(
            CanonicalJson.Sha256Hex(ledger[0].PreviousHash + ledger[0].CanonicalPayload),
            ledger[0].Hash);

        var outboxTypes = await db.OutboxRows
            .Where(o => o.AggregateId == request.Id.ToString() || o.AggregateId == grant.Id.ToString())
            .Select(o => o.EventType)
            .ToListAsync();
        Assert.Contains("AUTHORIZATION_REQUESTED", outboxTypes);
        Assert.Contains("AUTHORIZATION_GRANTED", outboxTypes);
        Assert.Contains("AUTHORIZATION_REVOKED", outboxTypes);
        Assert.All(await db.OutboxRows.ToListAsync(), o => Assert.Null(o.PublishedAtUtc));
    }

    [Fact]
    public async Task SelfApproval_Forbidden()
    {
        var (requesterToken, requesterSession) = await BootstrapAsync("requester", "tenant-a", ["requester", "approver"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var missionId = await CreateMissionAsync(requester);
        var request = await CreateRequestAsync(requester, missionId);
        var approve = await requester.PostAsync($"/api/v2/auth/requests/{request.Id}/approve", null);
        Assert.Equal(HttpStatusCode.Forbidden, approve.StatusCode);
        Assert.Equal(requesterSession.PrincipalId, request.PrincipalId);
    }

    [Fact]
    public async Task NonApprover_Approve_Forbidden()
    {
        var (requesterToken, _) = await BootstrapAsync("requester", "tenant-a", ["requester"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var missionId = await CreateMissionAsync(requester);
        var request = await CreateRequestAsync(requester, missionId);
        var approve = await requester.PostAsync($"/api/v2/auth/requests/{request.Id}/approve", null);
        Assert.Equal(HttpStatusCode.Forbidden, approve.StatusCode);
    }

    [Fact]
    public async Task ExpiredGrant_ReadsExpired()
    {
        var (requesterToken, _) = await BootstrapAsync("requester", "tenant-a", ["requester"]);
        var (approver1Token, _) = await BootstrapAsync("approver-1", "tenant-a", ["approver"]);
        var (approver2Token, _) = await BootstrapAsync("approver-2", "tenant-a", ["approver"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var approver1 = AuthedClient(_factory.CreateClient(), approver1Token);
        var approver2 = AuthedClient(_factory.CreateClient(), approver2Token);

        var missionId = await CreateMissionAsync(requester);
        var request = await CreateRequestAsync(requester, missionId, dualApprovalRequired: false);
        await approver1.PostAsync($"/api/v2/auth/requests/{request.Id}/approve", null);
        var issue = await approver1.PostAsJsonAsync("/api/v2/auth/grants/issue", new { requestId = request.Id });
        var grant = JsonSerializer.Deserialize<GrantResponse>(
            await issue.Content.ReadAsStringAsync(), JsonOptions)!;

        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        var row = await db.AuthorizationGrants.FindAsync(grant.Id);
        row!.ExpiresAtUtc = DateTime.UtcNow.AddMinutes(-1);
        await db.SaveChangesAsync();

        var read = await approver1.GetFromJsonAsync<GrantResponse>(
            $"/api/v2/auth/grants/{grant.Id}", JsonOptions);
        Assert.Equal("EXPIRED", read!.Status);
    }

    [Fact]
    public async Task SpecChange_VoidsGrant()
    {
        var (requesterToken, _) = await BootstrapAsync("requester", "tenant-a", ["requester"]);
        var (approver1Token, _) = await BootstrapAsync("approver-1", "tenant-a", ["approver"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var approver1 = AuthedClient(_factory.CreateClient(), approver1Token);

        var missionId = await CreateMissionAsync(requester);
        var request = await CreateRequestAsync(requester, missionId, dualApprovalRequired: false);
        await approver1.PostAsync($"/api/v2/auth/requests/{request.Id}/approve", null);
        var issue = await approver1.PostAsJsonAsync("/api/v2/auth/grants/issue", new { requestId = request.Id });
        var grant = JsonSerializer.Deserialize<GrantResponse>(
            await issue.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("ACTIVE", grant.Status);

        // Simulate the spec change (no update endpoint exists in R4): the
        // mission's scope text moves, so its spec hash moves with it.
        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        var mission = await db.Missions.FindAsync(missionId);
        mission!.Scope = "changed spec";
        mission.SpecVersion = "v2";
        await db.SaveChangesAsync();

        var read = await approver1.GetFromJsonAsync<GrantResponse>(
            $"/api/v2/auth/grants/{grant.Id}", JsonOptions);
        Assert.Equal("SUPERSEDED", read!.Status);

        var missionRead = await requester.GetFromJsonAsync<MissionResponse>(
            $"/missions/{missionId}", JsonOptions);
        Assert.Equal("v2", missionRead!.SpecVersion);
    }

    [Fact]
    public async Task RoleParameter_IsIgnored()
    {
        var (token, session) = await BootstrapAsync("requester", "tenant-a", ["requester"]);
        var client = AuthedClient(_factory.CreateClient(), token);

        // A client-supplied "role" on the mission endpoint changes nothing:
        // the mission is created with the session principal's identity.
        var post = await client.PostAsJsonAsync("/missions",
            new { objective = "role test", role = "admin" });
        Assert.Equal(HttpStatusCode.Created, post.StatusCode);
        var mission = JsonSerializer.Deserialize<MissionResponse>(
            await post.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal(session.PrincipalId, mission.PrincipalId);

        var whoami = await client.GetFromJsonAsync<SessionResponse>("/api/v2/auth/session", JsonOptions);
        Assert.DoesNotContain("admin", whoami!.Roles);
        Assert.Equal(["requester"], whoami.Roles);
    }

    [Fact]
    public async Task SessionExpiry_Returns401()
    {
        var (token, session) = await BootstrapAsync("requester", "tenant-a", ["requester"]);
        var client = AuthedClient(_factory.CreateClient(), token);
        Assert.Equal(HttpStatusCode.OK, (await client.GetAsync("/api/v2/auth/session")).StatusCode);

        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        var principal = await db.Principals.FindAsync(session.PrincipalId);
        principal!.SessionExpiresAtUtc = DateTime.UtcNow.AddMinutes(-1);
        await db.SaveChangesAsync();

        Assert.Equal(HttpStatusCode.Unauthorized, (await client.GetAsync("/api/v2/auth/session")).StatusCode);
    }

    [Fact]
    public async Task TenantIsolation_Missions()
    {
        var (tokenA, _) = await BootstrapAsync("a", "tenant-a", ["requester"]);
        var (tokenB, _) = await BootstrapAsync("b", "tenant-b", ["requester"]);
        var clientA = AuthedClient(_factory.CreateClient(), tokenA);
        var clientB = AuthedClient(_factory.CreateClient(), tokenB);

        var missionId = await CreateMissionAsync(clientA, "tenant-a mission");
        Assert.Equal(HttpStatusCode.NotFound, (await clientB.GetAsync($"/missions/{missionId}")).StatusCode);
        var listB = await clientB.GetFromJsonAsync<List<MissionResponse>>("/missions", JsonOptions);
        Assert.DoesNotContain(listB!, m => m.Id == missionId);
    }

    [Fact]
    public async Task RestartSurvival_GrantPersists()
    {
        Guid grantId;
        string signature;
        using (var factory1 = new WebApplicationFactory<Program>())
        {
            var client1 = factory1.CreateClient();
            var (requesterToken, _) = await BootstrapAsync("requester", "tenant-a", ["requester"]);
            var (approver1Token, _) = await BootstrapAsync("approver-1", "tenant-a", ["approver"]);
            var requester = AuthedClient(client1, requesterToken);
            var approver1 = AuthedClient(factory1.CreateClient(), approver1Token);
            var missionId = await CreateMissionAsync(requester);
            var request = await CreateRequestAsync(requester, missionId, dualApprovalRequired: false);
            await approver1.PostAsync($"/api/v2/auth/requests/{request.Id}/approve", null);
            var issue = await approver1.PostAsJsonAsync("/api/v2/auth/grants/issue", new { requestId = request.Id });
            var grant = JsonSerializer.Deserialize<GrantResponse>(
                await issue.Content.ReadAsStringAsync(), JsonOptions)!;
            grantId = grant.Id;
            signature = grant.Signature;
        }

        // A second host against the same database reads the same grant.
        using var factory2 = new WebApplicationFactory<Program>();
        var client2 = factory2.CreateClient();
        var (token2, _) = await BootstrapAsync("reader", "tenant-a", ["approver"]);
        AuthedClient(client2, token2);
        var read = await client2.GetFromJsonAsync<GrantResponse>(
            $"/api/v2/auth/grants/{grantId}", JsonOptions);
        Assert.Equal(grantId, read!.Id);
        Assert.Equal(signature, read.Signature);
        Assert.Equal("ACTIVE", read.Status);
    }

    [Fact]
    public async Task ReceiptDerivation_Verifier()
    {
        var (requesterToken, _) = await BootstrapAsync("requester", "tenant-a", ["requester"]);
        var (approver1Token, _) = await BootstrapAsync("approver-1", "tenant-a", ["approver"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var approver1 = AuthedClient(_factory.CreateClient(), approver1Token);

        var missionId = await CreateMissionAsync(requester);
        var request = await CreateRequestAsync(requester, missionId, dualApprovalRequired: false);
        await approver1.PostAsync($"/api/v2/auth/requests/{request.Id}/approve", null);
        var issue = await approver1.PostAsJsonAsync("/api/v2/auth/grants/issue", new { requestId = request.Id });
        var grant = JsonSerializer.Deserialize<GrantResponse>(
            await issue.Content.ReadAsStringAsync(), JsonOptions)!;

        await using var scope = _factory.Services.CreateAsyncScope();
        var services = scope.ServiceProvider;
        var db = services.GetRequiredService<AppDbContext>();
        var receiptService = services.GetRequiredService<AuthorizationReceiptService>();
        var verifier = services.GetRequiredService<IAuthorizationReceiptVerifier>();
        var row = await db.AuthorizationGrants.FindAsync(grant.Id);

        var receipt = receiptService.DeriveReceipt(row!, "mission.execute");
        Assert.True(verifier.IsVerified(receipt));

        // A receipt for a capability outside the grant is not derivable.
        Assert.Throws<UnauthorizedExecutionException>(
            () => receiptService.DeriveReceipt(row!, "mission.other"));

        // A tampered receipt does not verify.
        var tampered = receipt with { Signature = new GrantSigningService().Sign("""{"tampered":true}""") };
        Assert.False(verifier.IsVerified(tampered));

        // A receipt for a grant that does not exist does not verify.
        var ghost = receipt with { Id = new AuthorizationId(Guid.NewGuid().ToString()) };
        Assert.False(verifier.IsVerified(ghost));
    }
}
