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
/// R5 execution-runtime integration tests. Real local PostgreSQL (database
/// <c>miniconcierge_fix001_test</c>) — no mocks, no Testcontainers. The
/// fixture truncates runs/run_steps/queue_items + the authority tables +
/// missions before each test and never touches the development database.
///
/// Covers R5-AC1–AC15 + the seven S1-carried requirements (AC14: the R4
/// mission flow still works). R6 SUPERSEDES the C4 deferral recorded here
/// at R5 time: the C4 completion-gate conjunct is now ENFORCED (R6) — a
/// run completes WITH a capsule and C4SealPending = false, and a run
/// whose C4 check DENYs does not complete (see R6EvidenceTests).
/// </summary>
public sealed class R5ExecutionTests : IAsyncLifetime
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    private readonly WebApplicationFactory<Program> _factory;
    private readonly HttpClient _client;

    public R5ExecutionTests()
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
            "authorization_requests, policies, principals, runs, run_steps, queue_items, missions");
    }

    public Task DisposeAsync()
    {
        _client.Dispose();
        _factory.Dispose();
        return Task.CompletedTask;
    }

    // ---- helpers (mirroring AuthorizationApiTests) ----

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

    private async Task<Guid> CreateMissionAsync(HttpClient client, string objective = "R5 test mission")
    {
        var post = await client.PostAsJsonAsync("/missions", new { objective });
        Assert.Equal(HttpStatusCode.Created, post.StatusCode);
        var mission = JsonSerializer.Deserialize<MissionResponse>(
            await post.Content.ReadAsStringAsync(), JsonOptions)!;
        return mission.Id;
    }

    private async Task<Guid> CreateGrantAsync(
        HttpClient requester,
        HttpClient approver,
        Guid missionId,
        string[] capabilities)
    {
        var post = await requester.PostAsJsonAsync(
            "/api/v2/auth/requests",
            new
            {
                missionId,
                capabilities,
                sideEffectClass = "WRITE",
                targetResources = new[] { $"mission:{missionId}" },
                riskLevel = "MEDIUM",
                dualApprovalRequired = false,
                validUntilUtc = DateTime.UtcNow.AddHours(1),
            });
        Assert.Equal(HttpStatusCode.Created, post.StatusCode);
        var request = JsonSerializer.Deserialize<RequestResponse>(
            await post.Content.ReadAsStringAsync(), JsonOptions)!;

        var approve = await approver.PostAsync($"/api/v2/auth/requests/{request.Id}/approve", null);
        Assert.Equal(HttpStatusCode.OK, approve.StatusCode);

        var issue = await approver.PostAsJsonAsync("/api/v2/auth/grants/issue", new { requestId = request.Id });
        Assert.Equal(HttpStatusCode.OK, issue.StatusCode);
        var grant = JsonSerializer.Deserialize<GrantResponse>(
            await issue.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("ACTIVE", grant.Status);
        return grant.Id;
    }

    private async Task<(HttpStatusCode Status, DispatchResponse? Response, string Body)> DispatchAsync(
        HttpClient client,
        Guid missionId,
        Guid grantId,
        object[] steps,
        string idempotencyKey,
        int priority = 50)
    {
        var message = new HttpRequestMessage(HttpMethod.Post, "/api/v2/runs/dispatch")
        {
            Content = JsonContent.Create(new { missionId, grantId, priority, steps }),
        };
        message.Headers.Add("Idempotency-Key", idempotencyKey);
        var response = await client.SendAsync(message);
        var body = await response.Content.ReadAsStringAsync();
        var parsed = response.IsSuccessStatusCode
            ? JsonSerializer.Deserialize<DispatchResponse>(body, JsonOptions)
            : null;
        return (response.StatusCode, parsed, body);
    }

    private async Task<(HttpStatusCode Status, ClaimResponse? Response, string Body)> ClaimAsync(
        HttpClient workerClient,
        Guid grantId,
        string workerId)
    {
        var response = await workerClient.PostAsJsonAsync(
            "/api/v2/queue/claim", new { grantId, workerId });
        var body = await response.Content.ReadAsStringAsync();
        var parsed = response.IsSuccessStatusCode
            ? JsonSerializer.Deserialize<ClaimResponse>(body, JsonOptions)
            : null;
        return (response.StatusCode, parsed, body);
    }

    private async Task<(HttpStatusCode Status, RunResponse? Run, string Body)> ReportStepAsync(
        HttpClient workerClient,
        Guid runId,
        object body)
    {
        var response = await workerClient.PostAsJsonAsync($"/api/v2/runs/{runId}/steps", body);
        var text = await response.Content.ReadAsStringAsync();
        var parsed = response.IsSuccessStatusCode
            ? JsonSerializer.Deserialize<RunResponse>(text, JsonOptions)
            : null;
        return (response.StatusCode, parsed, text);
    }

    private async Task<(string RequesterToken, string ApproverToken, string WorkerToken, Guid MissionId, Guid GrantId)>
        SetupMissionWithGrantAsync(string[] capabilities)
    {
        var (requesterToken, _) = await BootstrapAsync("requester", "tenant-a", ["requester"]);
        var (approverToken, _) = await BootstrapAsync("approver-1", "tenant-a", ["approver"]);
        var (workerToken, _) = await BootstrapAsync("worker-1", "tenant-a", ["worker"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var approver = AuthedClient(_factory.CreateClient(), approverToken);
        var missionId = await CreateMissionAsync(requester);
        var grantId = await CreateGrantAsync(requester, approver, missionId, capabilities);
        return (requesterToken, approverToken, workerToken, missionId, grantId);
    }

    private static object LogStep(string name, string input) => new { name, action = "log", input };

    private static string Sha256(string text) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text))).ToLowerInvariant();

    private async Task<List<string>> OutboxTypesAsync(string aggregateId)
    {
        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        return await db.OutboxRows
            .Where(o => o.AggregateId == aggregateId)
            .Select(o => o.EventType)
            .ToListAsync();
    }

    // ---- AC1/AC2/AC5/AC8/AC11/AC15: the full LIVE run ----

    [Fact]
    public async Task FullRun_Dispatch_Claim_Complete_Live()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);

        var steps = new[] { LogStep("note-a", "one"), LogStep("note-b", "two") };
        var (dispatchStatus, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, steps, "r5-full-001");
        Assert.Equal(HttpStatusCode.Created, dispatchStatus);
        var run = dispatch!.Run;
        Assert.Equal("QUEUED", run.Status);
        Assert.Equal("LIVE", run.ExecutionKind);
        Assert.False(run.C4SealPending);
        Assert.Equal(1, run.Attempt);
        Assert.Equal(0, run.StepIndex);
        Assert.Equal(2, run.Steps.Count);
        Assert.NotNull(dispatch.Receipt);
        Assert.Equal("mission.execute", dispatch.Receipt!.Capability);

        // The mission is QUEUED; the queue lists the item at position 1.
        var mission = await requester.GetFromJsonAsync<MissionResponse>($"/missions/{missionId}", JsonOptions);
        Assert.Equal("QUEUED", mission!.Status);
        var items = await worker.GetFromJsonAsync<List<QueueItemResponse>>("/api/v2/queue/items", JsonOptions);
        Assert.Single(items!);
        Assert.Equal(missionId, items![0].MissionId);
        Assert.Equal(1, items[0].Position);
        Assert.Equal("QUEUED", items[0].RunStatus);

        // Claim: one worker gets it, the receipt is handed over.
        var (claimStatus, claim, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.OK, claimStatus);
        Assert.Equal(run.Id, claim!.Run.Id);
        Assert.Equal("RUNNING", claim.Run.Status);
        Assert.Equal("worker-1", claim.Run.WorkerId);
        Assert.NotNull(claim.Run.ClaimLeaseExpiresAtUtc);
        Assert.Equal(dispatch.Receipt.Id, claim!.Receipt.Id);

        // Step 0 completes with a real artifact digest behind it.
        var artifactBytes = Encoding.UTF8.GetBytes("artifact-a");
        var (step0Status, afterStep0, _) = await ReportStepAsync(worker, run.Id, new
        {
            stepIndex = 0,
            status = "completed",
            logText = "one",
            artifacts = new[] { new { name = "a.txt", contentBase64 = Convert.ToBase64String(artifactBytes) } },
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, step0Status);
        Assert.Equal("RUNNING", afterStep0!.Status);
        Assert.Equal(1, afterStep0.StepIndex);
        Assert.Equal(Sha256("one"), afterStep0.Steps[0].LogDigest);
        Assert.Contains(Sha256("artifact-a"), afterStep0.Steps[0].ArtifactDigestsJson);

        // Step 1 completes the run: COMPLETED with a capsule (R6 enforces
        // the C4 conjunct at the completion transition — the R5 deferral
        // "C4 seal pending" is superseded; see the class docstring).
        var (step1Status, completed, _) = await ReportStepAsync(worker, run.Id, new
        {
            stepIndex = 1,
            status = "completed",
            logText = "two",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, step1Status);
        Assert.Equal("COMPLETED", completed!.Status);
        Assert.False(completed.C4SealPending);
        Assert.Equal(Sha256("two"), completed.Steps[1].LogDigest);

        // One outbox row per transition (AC11), terminal ledger entry (AC8).
        var runOutbox = await OutboxTypesAsync(run.Id.ToString());
        Assert.Contains("RUN_DISPATCHED", runOutbox);
        Assert.Contains("RUN_CLAIMED", runOutbox);
        Assert.Equal(2, runOutbox.Count(t => t == "RUN_STEP_COMPLETED"));
        Assert.Contains("RUN_COMPLETED", runOutbox);
        var missionOutbox = await OutboxTypesAsync(missionId.ToString());
        Assert.Contains("MISSION_QUEUED", missionOutbox);

        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        var ledger = await db.LedgerEntries
            .Where(e => e.AggregateId == run.Id.ToString() && e.EntryType == "RUN_COMPLETED")
            .ToListAsync();
        Assert.Single(ledger);
        Assert.Contains("c4SealPending", ledger[0].CanonicalPayload);
        // C4 IS enforced by R6: the seal entry exists (entry type
        // CAPSULE_SEALED, not the R5-time placeholder RUN_C4_SEALED) and
        // the gate decisions record c4Enforced: true.
        Assert.Empty(await db.LedgerEntries
            .Where(e => e.EntryType == "RUN_C4_SEALED")
            .ToListAsync());
        Assert.NotEmpty(await db.LedgerEntries
            .Where(e => e.EntryType == "CAPSULE_SEALED")
            .ToListAsync());
        var storedRun = await db.Runs.FindAsync(run.Id);
        Assert.Contains("\"c4Enforced\":true", storedRun!.GateDecisionsJson);
        Assert.Contains("\"c4Pending\":true", storedRun.GateDecisionsJson);
        var item = await db.QueueItems.FirstAsync(q => q.RunId == run.Id);
        Assert.False(item.Eligibility);
        Assert.Equal("completed", item.EligibilityReason);
    }

    // ---- AC3: idempotency ----

    [Fact]
    public async Task Dispatch_WithoutIdempotencyKey_Returns400()
    {
        var (requesterToken, _, _, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var response = await requester.PostAsJsonAsync("/api/v2/runs/dispatch", new
        {
            missionId,
            grantId,
            priority = 50,
            steps = new[] { LogStep("s", "x") },
        });
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Dispatch_SameKey_Replays_SameRun()
    {
        var (requesterToken, _, _, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var steps = new[] { LogStep("s", "x") };

        var (firstStatus, first, _) = await DispatchAsync(requester, missionId, grantId, steps, "r5-replay-001");
        Assert.Equal(HttpStatusCode.Created, firstStatus);

        var (secondStatus, second, _) = await DispatchAsync(requester, missionId, grantId, steps, "r5-replay-001");
        Assert.Equal(HttpStatusCode.OK, secondStatus);
        Assert.Equal(first!.Run.Id, second!.Run.Id);

        // The same key for a different mission is a client error, not a replay.
        var otherMissionId = await CreateMissionAsync(requester, "other mission");
        var (thirdStatus, _, thirdBody) = await DispatchAsync(
            requester, otherMissionId, grantId, steps, "r5-replay-001");
        Assert.Equal(HttpStatusCode.BadRequest, thirdStatus);
        Assert.Contains("idempotency-key-mismatch", thirdBody);

        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        Assert.Equal(1, await db.Runs.CountAsync(r => r.IdempotencyKey == "r5-replay-001"));
    }

    // ---- AC9: admission refusal ----

    [Fact]
    public async Task Dispatch_ExpiredGrant_Refused_And_MissionBlocked()
    {
        var (requesterToken, _, _, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);

        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var row = await db.AuthorizationGrants.FindAsync(grantId);
            row!.ExpiresAtUtc = DateTime.UtcNow.AddMinutes(-1);
            await db.SaveChangesAsync();
        }

        var (status, _, body) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-expired-001");
        Assert.Equal(HttpStatusCode.Forbidden, status);
        // The error code is the category ("grant-invalid"); the specific
        // C1 reason ("grant-expired") is preserved in reasonCode.
        using var errorDoc = JsonDocument.Parse(body);
        var error = errorDoc.RootElement.GetProperty("error");
        Assert.Equal("grant-invalid", error.GetProperty("code").GetString());
        Assert.Equal("grant-expired", error.GetProperty("reasonCode").GetString());

        var mission = await requester.GetFromJsonAsync<MissionResponse>($"/missions/{missionId}", JsonOptions);
        Assert.Equal("BLOCKED", mission!.Status);
        var missionOutbox = await OutboxTypesAsync(missionId.ToString());
        Assert.Contains("MISSION_BLOCKED", missionOutbox);
    }

    // ---- AC6: atomic claim + lease ----

    [Fact]
    public async Task Claim_TwoWorkers_Race_OneWins()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-race-001");
        Assert.Equal(HttpStatusCode.Created, status);

        var workerA = AuthedClient(_factory.CreateClient(), workerToken);
        var (workerBToken, _) = await BootstrapAsync("worker-2", "tenant-a", ["worker"]);
        var workerB = AuthedClient(_factory.CreateClient(), workerBToken);

        var claimA = ClaimAsync(workerA, grantId, "worker-a");
        var claimB = ClaimAsync(workerB, grantId, "worker-b");
        var results = await Task.WhenAll(claimA, claimB);
        var codes = results.Select(r => r.Status).OrderBy(c => c).ToList();
        Assert.Equal([HttpStatusCode.NotFound, HttpStatusCode.OK], codes);
        var winner = results.Single(r => r.Status == HttpStatusCode.OK);
        Assert.Equal(dispatch!.Run.Id, winner.Response!.Run.Id);
    }

    [Fact]
    public async Task Claim_ExpiredGrant_Refused_RunStaysQueued()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);
        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-claim-expired-001");
        Assert.Equal(HttpStatusCode.Created, status);

        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var row = await db.AuthorizationGrants.FindAsync(grantId);
            row!.ExpiresAtUtc = DateTime.UtcNow.AddMinutes(-1);
            await db.SaveChangesAsync();
        }

        var (claimStatus, _, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.Forbidden, claimStatus);

        var run = await requester.GetFromJsonAsync<RunResponse>($"/api/v2/runs/{dispatch!.Run.Id}", JsonOptions);
        Assert.Equal("QUEUED", run!.Status);
        var runOutbox = await OutboxTypesAsync(dispatch.Run.Id.ToString());
        Assert.Contains("RUN_CLAIM_REFUSED", runOutbox);
    }

    [Fact]
    public async Task LeaseExpiry_Requeues_And_Reclaims()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var workerA = AuthedClient(_factory.CreateClient(), workerToken);
        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-lease-001");
        Assert.Equal(HttpStatusCode.Created, status);

        var (claimStatus, claim, _) = await ClaimAsync(workerA, grantId, "worker-a");
        Assert.Equal(HttpStatusCode.OK, claimStatus);

        // Simulate a crashed worker: the lease lapses.
        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var row = await db.Runs.FindAsync(claim!.Run.Id);
            row!.ClaimLeaseExpiresAtUtc = DateTime.UtcNow.AddMinutes(-1);
            await db.SaveChangesAsync();
        }

        var (workerBToken, _) = await BootstrapAsync("worker-2", "tenant-a", ["worker"]);
        var workerB = AuthedClient(_factory.CreateClient(), workerBToken);
        var (reclaimStatus, reclaim, _) = await ClaimAsync(workerB, grantId, "worker-b");
        Assert.Equal(HttpStatusCode.OK, reclaimStatus);
        Assert.Equal(claim.Run.Id, reclaim!.Run.Id);
        Assert.Equal("worker-b", reclaim.Run.WorkerId);
        var runOutbox = await OutboxTypesAsync(claim.Run.Id.ToString());
        Assert.Contains("RUN_REQUEUED", runOutbox);
    }

    // ---- AC15: receipt + worker binding on step reports ----

    [Fact]
    public async Task StepReport_WrongWorker_Refused()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var workerA = AuthedClient(_factory.CreateClient(), workerToken);
        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-wrong-worker-001");
        Assert.Equal(HttpStatusCode.Created, status);
        var (claimStatus, claim, _) = await ClaimAsync(workerA, grantId, "worker-a");
        Assert.Equal(HttpStatusCode.OK, claimStatus);

        var (workerBToken, _) = await BootstrapAsync("worker-2", "tenant-a", ["worker"]);
        var workerB = AuthedClient(_factory.CreateClient(), workerBToken);
        var (reportStatus, _, body) = await ReportStepAsync(workerB, dispatch!.Run.Id, new
        {
            stepIndex = 0,
            status = "completed",
            logText = "x",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-b",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.Forbidden, reportStatus);
        Assert.Contains("worker-mismatch", body);
    }

    [Fact]
    public async Task StepReport_TamperedReceipt_Refused()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);
        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-tampered-001");
        Assert.Equal(HttpStatusCode.Created, status);
        var (claimStatus, claim, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.OK, claimStatus);

        var tampered = claim!.Receipt with { Signature = new string('A', claim!.Receipt.Signature.Length) };
        var (reportStatus, _, body) = await ReportStepAsync(worker, dispatch!.Run.Id, new
        {
            stepIndex = 0,
            status = "completed",
            logText = "x",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = tampered,
        });
        Assert.Equal(HttpStatusCode.Forbidden, reportStatus);
        Assert.Contains("receipt-unverified", body);
    }

    // ---- AC4: retry / dead-letter ----

    [Fact]
    public async Task StepReport_TransientFailure_Retries_Then_Completes()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);
        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-retry-001");
        Assert.Equal(HttpStatusCode.Created, status);
        var (claimStatus, claim, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.OK, claimStatus);

        var (failStatus, retrying, _) = await ReportStepAsync(worker, dispatch!.Run.Id, new
        {
            stepIndex = 0,
            status = "failed",
            logText = "disk hiccup",
            artifacts = Array.Empty<object>(),
            failureKind = "transient",
            failureReason = "disk hiccup",
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, failStatus);
        Assert.Equal("RETRYING", retrying!.Status);
        Assert.Equal(2, retrying.Attempt);
        Assert.Equal($"idem_{missionId}_2", retrying.IdempotencyKey);
        Assert.Equal(1, retrying.Steps[0].RetryCount);
        var runOutbox = await OutboxTypesAsync(dispatch.Run.Id.ToString());
        Assert.Contains("RUN_RETRYING", runOutbox);

        var (doneStatus, completed, _) = await ReportStepAsync(worker, dispatch.Run.Id, new
        {
            stepIndex = 0,
            status = "completed",
            logText = "x",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, doneStatus);
        Assert.Equal("COMPLETED", completed!.Status);
    }

    [Fact]
    public async Task StepReport_PermanentFailure_DeadLetters()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);
        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-deadletter-001");
        Assert.Equal(HttpStatusCode.Created, status);
        var (claimStatus, claim, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.OK, claimStatus);

        var (failStatus, dead, _) = await ReportStepAsync(worker, dispatch!.Run.Id, new
        {
            stepIndex = 0,
            status = "failed",
            logText = "cannot execute as declared",
            artifacts = Array.Empty<object>(),
            failureKind = "permanent",
            failureReason = "cannot execute as declared",
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, failStatus);
        Assert.Equal("DEAD_LETTER", dead!.Status);
        Assert.Contains("permanent-failure", dead.FailureRecord);

        var runOutbox = await OutboxTypesAsync(dispatch.Run.Id.ToString());
        Assert.Contains("RUN_DEAD_LETTERED", runOutbox);
        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        Assert.Single(await db.LedgerEntries
            .Where(e => e.AggregateId == dispatch.Run.Id.ToString() && e.EntryType == "RUN_DEAD_LETTERED")
            .ToListAsync());
        var mission = await requester.GetFromJsonAsync<MissionResponse>($"/missions/{missionId}", JsonOptions);
        Assert.Equal("DEAD_LETTER", mission!.Status);
    }

    // ---- AC5: HOLD / resume / abort ----

    [Fact]
    public async Task Hold_Resume_PreservesExactStep()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);
        var steps = new[] { LogStep("a", "one"), LogStep("b", "two") };
        var (status, dispatch, _) = await DispatchAsync(requester, missionId, grantId, steps, "r5-hold-001");
        Assert.Equal(HttpStatusCode.Created, status);
        var (claimStatus, claim, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.OK, claimStatus);

        var (step0Status, _, _) = await ReportStepAsync(worker, dispatch!.Run.Id, new
        {
            stepIndex = 0,
            status = "completed",
            logText = "one",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, step0Status);

        var hold = await requester.PostAsJsonAsync(
            $"/api/v2/runs/{dispatch.Run.Id}/hold", new { partialOutputs = new { done = 1 } });
        Assert.Equal(HttpStatusCode.OK, hold.StatusCode);
        var held = JsonSerializer.Deserialize<RunResponse>(
            await hold.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("HOLD", held.Status);
        Assert.Equal(1, held.StepIndex);
        Assert.Contains("\"done\":1", held.PartialOutputsJson);

        // A step report on a HOLD run is refused (409).
        var (refusedStatus, _, refusedBody) = await ReportStepAsync(worker, dispatch.Run.Id, new
        {
            stepIndex = 1,
            status = "completed",
            logText = "two",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.Conflict, refusedStatus);
        Assert.Contains("invalid-transition", refusedBody);

        // Resume: the lease is still live, so the same worker continues.
        var resume = await requester.PostAsync($"/api/v2/runs/{dispatch.Run.Id}/resume", null);
        Assert.Equal(HttpStatusCode.OK, resume.StatusCode);
        var resumed = JsonSerializer.Deserialize<RunResponse>(
            await resume.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("RUNNING", resumed.Status);
        Assert.Equal("worker-1", resumed.WorkerId);
        Assert.Equal(1, resumed.StepIndex);

        var (doneStatus, completed, _) = await ReportStepAsync(worker, dispatch.Run.Id, new
        {
            stepIndex = 1,
            status = "completed",
            logText = "two",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, doneStatus);
        Assert.Equal("COMPLETED", completed!.Status);
    }

    [Fact]
    public async Task Abort_IsFailSafe_AfterGrantRevoked()
    {
        var (requesterToken, approverToken, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var approver = AuthedClient(_factory.CreateClient(), approverToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);
        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-abort-001");
        Assert.Equal(HttpStatusCode.Created, status);
        var (claimStatus, _, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.OK, claimStatus);

        // Revoke the grant: HOLD would now fail closed, but abort must not.
        var revoke = await approver.PostAsJsonAsync(
            $"/api/v2/auth/grants/{grantId}/revoke", new { reason = "test revocation" });
        Assert.Equal(HttpStatusCode.OK, revoke.StatusCode);

        var abort = await approver.PostAsJsonAsync(
            $"/api/v2/runs/{dispatch!.Run.Id}/abort", new { reason = "operator stop" });
        Assert.Equal(HttpStatusCode.OK, abort.StatusCode);
        var aborted = JsonSerializer.Deserialize<RunResponse>(
            await abort.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("CANCELLED", aborted.Status);
        Assert.Equal("operator stop", aborted.FailureRecord);

        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        Assert.Single(await db.LedgerEntries
            .Where(e => e.AggregateId == dispatch.Run.Id.ToString() && e.EntryType == "RUN_CANCELLED")
            .ToListAsync());
    }

    [Fact]
    public async Task Abort_NonGranteeNonApprover_Refused()
    {
        var (requesterToken, _, _, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-abort-403-001");
        Assert.Equal(HttpStatusCode.Created, status);

        var (otherToken, _) = await BootstrapAsync("other", "tenant-a", ["requester"]);
        var other = AuthedClient(_factory.CreateClient(), otherToken);
        var abort = await other.PostAsJsonAsync(
            $"/api/v2/runs/{dispatch!.Run.Id}/abort", new { reason = "not mine" });
        Assert.Equal(HttpStatusCode.Forbidden, abort.StatusCode);
    }

    // ---- AC7: fan-out ----

    [Fact]
    public async Task FanOut_Default_One_Active_Run()
    {
        var (requesterToken, _, _, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var steps = new[] { LogStep("s", "x") };
        var (firstStatus, _, _) = await DispatchAsync(requester, missionId, grantId, steps, "r5-fanout-001");
        Assert.Equal(HttpStatusCode.Created, firstStatus);

        var (secondStatus, _, secondBody) = await DispatchAsync(
            requester, missionId, grantId, steps, "r5-fanout-002");
        Assert.Equal(HttpStatusCode.Conflict, secondStatus);
        Assert.Contains("fan-out-refused", secondBody);
    }

    [Fact]
    public async Task FanOut_GrantCapability_AllowsTwo()
    {
        var (requesterToken, _, _, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute", "mission.fanout:2"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var steps = new[] { LogStep("s", "x") };
        var (firstStatus, _, _) = await DispatchAsync(requester, missionId, grantId, steps, "r5-fanout2-001");
        Assert.Equal(HttpStatusCode.Created, firstStatus);
        var (secondStatus, second, _) = await DispatchAsync(requester, missionId, grantId, steps, "r5-fanout2-002");
        Assert.Equal(HttpStatusCode.Created, secondStatus);
        Assert.NotNull(second);
    }

    // ---- AC10: queue ordering ----

    [Fact]
    public async Task QueueList_Ordering_ByPriority()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);
        var steps = new[] { LogStep("s", "x") };
        var (lowStatus, _, _) = await DispatchAsync(requester, missionId, grantId, steps, "r5-queue-low", priority: 10);
        Assert.Equal(HttpStatusCode.Created, lowStatus);

        // A second mission at higher priority sorts first.
        var mission2Id = await CreateMissionAsync(requester, "higher priority mission");
        var grant2Id = await CreateGrantAsync(requester,
            AuthedClient(_factory.CreateClient(), (await BootstrapAsync("approver-2", "tenant-a", ["approver"])).Token),
            mission2Id, ["mission.approve", "mission.execute"]);
        var (highStatus, _, _) = await DispatchAsync(requester, mission2Id, grant2Id, steps, "r5-queue-high", priority: 90);
        Assert.Equal(HttpStatusCode.Created, highStatus);

        var items = await worker.GetFromJsonAsync<List<QueueItemResponse>>("/api/v2/queue/items", JsonOptions);
        Assert.Equal(2, items!.Count);
        Assert.Equal(mission2Id, items[0].MissionId);
        Assert.Equal(1, items[0].Position);
        Assert.Equal(90, items[0].Priority);
        Assert.Equal(missionId, items[1].MissionId);
        Assert.Equal(2, items[1].Position);
    }

    // ---- §5.1: mission reads include run links ----

    [Fact]
    public async Task MissionRead_IncludesRunLinks()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);

        // A fresh mission has no run links.
        var fresh = await requester.GetFromJsonAsync<MissionResponse>($"/missions/{missionId}", JsonOptions);
        Assert.Empty(fresh!.Runs);

        var (status, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, new[] { LogStep("s", "x") }, "r5-runlinks-001");
        Assert.Equal(HttpStatusCode.Created, status);

        var linked = await requester.GetFromJsonAsync<MissionResponse>($"/missions/{missionId}", JsonOptions);
        var link = Assert.Single(linked!.Runs);
        Assert.Equal(dispatch!.Run.Id, link.RunId);
        Assert.Equal("QUEUED", link.Status);
        Assert.Equal("LIVE", link.ExecutionKind);
        Assert.Equal(grantId, link.GrantId);
        Assert.False(link.C4SealPending);

        // The run read carries its gate decisions (the §5.1 "gate decisions" link).
        var run = await requester.GetFromJsonAsync<RunResponse>($"/api/v2/runs/{dispatch.Run.Id}", JsonOptions);
        Assert.Contains("dispatch-c1", run!.GateDecisionsJson);
        Assert.Contains("dispatch-c3", run.GateDecisionsJson);

        // After completion the link follows the run.
        var (claimStatus, claim, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.OK, claimStatus);
        var (doneStatus, _, _) = await ReportStepAsync(worker, dispatch.Run.Id, new
        {
            stepIndex = 0,
            status = "completed",
            logText = "x",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, doneStatus);
        var done = await requester.GetFromJsonAsync<MissionResponse>($"/missions/{missionId}", JsonOptions);
        var doneLink = Assert.Single(done!.Runs);
        Assert.Equal("COMPLETED", doneLink.Status);
        // R6: a completed run carries its capsule (seal pending cleared).
        Assert.False(doneLink.C4SealPending);
        Assert.NotNull(doneLink.CapsuleId);
    }

    // ---- AC14: R4 regression — the S1 mission flow still works ----

    [Fact]
    public async Task R4_Regression_MissionRoundTrip()
    {
        var (requesterToken, _, _, _, _) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);

        var post = await requester.PostAsJsonAsync(
            "/missions",
            new { objective = "Prove the R5 changes did not break S1", scope = "S1", acceptanceCriteria = "AC1-AC8" });
        Assert.Equal(HttpStatusCode.Created, post.StatusCode);
        var createdBody = await post.Content.ReadAsStringAsync();
        var created = JsonSerializer.Deserialize<MissionResponse>(createdBody, JsonOptions)!;

        var get = await requester.GetAsync($"/missions/{created.Id}");
        Assert.Equal(HttpStatusCode.OK, get.StatusCode);
        var gotBody = await get.Content.ReadAsStringAsync();
        Assert.Equal(Sha256(createdBody), Sha256(gotBody));
        var got = JsonSerializer.Deserialize<MissionResponse>(gotBody, JsonOptions)!;
        Assert.Equal("Created", got.Status);
    }
}
