using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Endpoints;
using MiniConcierge.Api.Models;
using MiniConcierge.Api.Services;
using Xunit;

namespace MiniConcierge.Api.Tests;

/// <summary>
/// R6 evidence-verification integration tests. Real local PostgreSQL
/// (database <c>miniconcierge_fix001_test</c>) — no mocks, no
/// Testcontainers. The fixture truncates the evidence tables + runs /
/// run_steps / queue_items + the authority tables + missions before each
/// test and never touches the development database.
/// Covers R6-AC1–AC9 + AC13 (AC10/AC11/AC12 are build/test-count, secret
/// scan, and regression — see the R6 receipt). The C4 completion-gate
/// conjunct is ENFORCED here (R5 recorded it NOT YET ENFORCED): a run
/// completes WITH a capsule and C4SealPending = false, and a run whose
/// C4 check DENYs does NOT complete.
/// </summary>
public sealed class R6EvidenceTests : IAsyncLifetime
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    private readonly WebApplicationFactory<Program> _factory;
    private readonly HttpClient _client;

    public R6EvidenceTests()
    {
        // The API resolves its connection string + signing keys from the
        // process environment (see Program.cs / GrantSigningService /
        // EvidenceSigningService).
        Environment.SetEnvironmentVariable("PGDATABASE", "miniconcierge_fix001_test");
        Environment.SetEnvironmentVariable("MINICONCIERGE_API_CONNECTION", null);
        Environment.SetEnvironmentVariable("MINIGOVERN_ED25519_PRIVATE_KEY", GrantSigningTests.TestSeedBase64);
        Environment.SetEnvironmentVariable("MINIGOVERN_KEY_FILE", null);
        Environment.SetEnvironmentVariable("MINIEVIDENCE_ED25519_PRIVATE_KEY", EvidenceSigningTests.TestSeedBase64);
        Environment.SetEnvironmentVariable("MINIEVIDENCE_KEY_FILE", null);
        Environment.SetEnvironmentVariable("MINIGOVERN_DEV_BOOTSTRAP", "true");
        _factory = new WebApplicationFactory<Program>();
        _client = _factory.CreateClient();
    }

    public async Task InitializeAsync()
    {
        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        await db.Database.ExecuteSqlRawAsync(
            "TRUNCATE TABLE verification_records, evidence_items, capsules, ledger_entries, outbox_rows, " +
            "authorization_grants, authorization_requests, policies, principals, runs, run_steps, queue_items, missions");
    }

    public Task DisposeAsync()
    {
        _client.Dispose();
        _factory.Dispose();
        return Task.CompletedTask;
    }

    // ---- helpers (mirroring R5ExecutionTests) ----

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

    private async Task<Guid> CreateMissionAsync(HttpClient client, string objective = "R6 test mission")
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

    /// <summary>Runs a 2-step mission to completion (C4 ALLOW): returns the requester client + run id.</summary>
    private async Task<(HttpClient Requester, Guid RunId)> CompleteTwoStepRunAsync(string keySuffix)
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);

        var steps = new[] { LogStep("note-a", "one"), LogStep("note-b", "two") };
        var (dispatchStatus, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, steps, $"r6-full-{keySuffix}");
        Assert.Equal(HttpStatusCode.Created, dispatchStatus);
        var run = dispatch!.Run;

        var (claimStatus, claim, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.OK, claimStatus);

        var (step0Status, _, _) = await ReportStepAsync(worker, run.Id, new
        {
            stepIndex = 0,
            status = "completed",
            logText = "one",
            artifacts = new[] { new { name = "a.txt", contentBase64 = Convert.ToBase64String(Encoding.UTF8.GetBytes("artifact-a")) } },
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim!.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, step0Status);

        var (step1Status, completed, _) = await ReportStepAsync(worker, run.Id, new
        {
            stepIndex = 1,
            status = "completed",
            logText = "two",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim.Receipt,
        });
        Assert.Equal(HttpStatusCode.OK, step1Status);
        Assert.Equal("COMPLETED", completed!.Status);
        return (requester, run.Id);
    }

    private async Task<Capsule> LoadCapsuleForRunAsync(Guid runId)
    {
        await using var scope = _factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        return await db.Capsules.SingleAsync(c => c.RunId == runId);
    }

    private async Task<List<CapsuleResponse>> ListCapsulesAsync(HttpClient client, Guid missionId)
    {
        var response = await client.GetAsync($"/api/v2/capsules?missionId={missionId}");
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        return JsonSerializer.Deserialize<List<CapsuleResponse>>(
            await response.Content.ReadAsStringAsync(), JsonOptions)!;
    }

    // ---- AC1: the capsule's signature verifies with the real public key ----

    [Fact]
    public async Task SealAndVerify_FullRun_CapsuleVerifiesWithPublicKey()
    {
        var (requester, runId) = await CompleteTwoStepRunAsync("ac1");
        var missionId = (await requester.GetFromJsonAsync<RunResponse>($"/api/v2/runs/{runId}", JsonOptions))!.MissionId;

        // The run completed WITH a capsule: C4 ALLOW, seal pending cleared.
        var run = await requester.GetFromJsonAsync<RunResponse>($"/api/v2/runs/{runId}", JsonOptions);
        Assert.Equal("COMPLETED", run!.Status);
        Assert.False(run.C4SealPending);
        Assert.Contains("\"gate\":\"c4\"", run.GateDecisionsJson);
        Assert.Contains("\"outcome\":\"ALLOW\"", run.GateDecisionsJson);

        // The capsule is durable: psql-equivalent read-back via the context.
        // The C4 check verified it during completion, so it is VERIFIED.
        var capsule = await LoadCapsuleForRunAsync(runId);
        Assert.Equal("VERIFIED", capsule.VerificationStatus);
        Assert.Equal(64, capsule.CapsuleDigest.Length);
        Assert.Equal(64, capsule.EvidenceMerkleRoot.Length);
        Assert.Equal("minievidence-ed25519-primary", capsule.KeyId);

        // The public-key endpoint returns the key the signature verifies against.
        var keyResponse = await requester.GetFromJsonAsync<PublicKeyResponse>("/api/v2/evidence/public-key", JsonOptions);
        Assert.Equal("minievidence-ed25519-primary", keyResponse!.KeyId);
        Assert.Equal(capsule.EvidencePublicKeyBase64, keyResponse.PublicKeyBase64);

        // The signature verifies with the real public key (direct check,
        // not only via the API).
        var signing = new EvidenceSigningService(new ConfigurationBuilder()
            .AddInMemoryCollection(new Dictionary<string, string?>
            {
                ["Evidence:KeyId"] = "minievidence-ed25519-primary",
            })
            .Build());
        Assert.True(signing.VerifyWithKey(capsule.CapsuleDigest, capsule.Signature, capsule.EvidencePublicKeyBase64));

        // The verify endpoint returns VERIFIED, and the capsule read
        // carries the latest verification.
        var verify = await requester.PostAsync($"/api/v2/capsules/{capsule.Id}/verify", null);
        Assert.Equal(HttpStatusCode.OK, verify.StatusCode);
        var verdict = JsonSerializer.Deserialize<VerifyResponse>(
            await verify.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("VERIFIED", verdict.Result);
        Assert.True(verdict.SignatureValid);
        Assert.True(verdict.ReplayMatches);
        Assert.Equal(capsule.EvidenceMerkleRoot, verdict.RecomputedMerkleRoot);

        var read = await requester.GetFromJsonAsync<CapsuleResponse>($"/api/v2/capsules/{capsule.Id}", JsonOptions);
        Assert.Equal("VERIFIED", read!.VerificationStatus);
        Assert.NotNull(read.LatestVerification);
        Assert.Equal("VERIFIED", read.LatestVerification!.Result);

        // The mission read links the run to its capsule.
        var mission = await requester.GetFromJsonAsync<MissionResponse>($"/missions/{missionId}", JsonOptions);
        var link = Assert.Single(mission!.Runs);
        Assert.Equal(capsule.Id, link.CapsuleId);
    }

    // ---- AC2 + AC3 + AC8: tamper fails verification; C4 DENY refuses completion ----

    [Fact]
    public async Task TamperedLeaf_FailsVerification_AndIsNotSilentlyResealed()
    {
        var (requester, runId) = await CompleteTwoStepRunAsync("ac2");
        var capsule = await LoadCapsuleForRunAsync(runId);

        // Tamper one stored leaf (the step-0 log digest in Postgres).
        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var step0 = await db.RunSteps.SingleAsync(s => s.RunId == runId && s.StepIndex == 0);
            step0.LogDigest = Sha256("tampered-log");
            await db.SaveChangesAsync();
        }

        // Verification returns FAILED, recorded as a verification record.
        var verify = await requester.PostAsync($"/api/v2/capsules/{capsule.Id}/verify", null);
        Assert.Equal(HttpStatusCode.OK, verify.StatusCode);
        var verdict = JsonSerializer.Deserialize<VerifyResponse>(
            await verify.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("FAILED", verdict.Result);
        Assert.False(verdict.ReplayMatches);
        Assert.NotEqual(capsule.EvidenceMerkleRoot, verdict.RecomputedMerkleRoot);

        // The capsule is NOT silently re-sealed: same capsule id, status
        // FAILED, and the FAILED attempt is a durable record + ledger
        // entry + outbox row.
        var read = await requester.GetFromJsonAsync<CapsuleResponse>($"/api/v2/capsules/{capsule.Id}", JsonOptions);
        Assert.Equal(capsule.CapsuleId, read!.CapsuleId);
        Assert.Equal("FAILED", read.VerificationStatus);

        await using var scope2 = _factory.Services.CreateAsyncScope();
        var db2 = scope2.ServiceProvider.GetRequiredService<AppDbContext>();
        Assert.Single(await db2.Capsules.Where(c => c.RunId == runId).ToListAsync());
        var records = await db2.VerificationRecords.Where(v => v.CapsuleId == capsule.Id).ToListAsync();
        Assert.Contains(records, r => r.Result == "FAILED");
        Assert.NotEmpty(await db2.LedgerEntries
            .Where(e => e.AggregateId == capsule.Id.ToString() && e.EntryType == "CAPSULE_VERIFICATION_FAILED")
            .ToListAsync());
        Assert.NotEmpty(await db2.OutboxRows
            .Where(o => o.AggregateId == capsule.Id.ToString() && o.EventType == "CAPSULE_VERIFICATION_FAILED")
            .ToListAsync());
    }

    [Fact]
    public async Task C4Deny_RefusesCompletion_AndSealAfterRepair_Allows()
    {
        var (requesterToken, _, workerToken, missionId, grantId) =
            await SetupMissionWithGrantAsync(["mission.approve", "mission.execute"]);
        var requester = AuthedClient(_factory.CreateClient(), requesterToken);
        var worker = AuthedClient(_factory.CreateClient(), workerToken);

        var steps = new[] { LogStep("note-a", "one"), LogStep("note-b", "two") };
        var (dispatchStatus, dispatch, _) = await DispatchAsync(
            requester, missionId, grantId, steps, "r6-deny-001");
        Assert.Equal(HttpStatusCode.Created, dispatchStatus);
        var run = dispatch!.Run;

        var (claimStatus, claim, _) = await ClaimAsync(worker, grantId, "worker-1");
        Assert.Equal(HttpStatusCode.OK, claimStatus);

        var (step0Status, _, _) = await ReportStepAsync(worker, run.Id, new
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

        // Remove the mandatory evidence the seal needs: the grant's
        // policy row. The C4 check must DENY at the last step.
        Policy policyRow;
        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var grant = await db.AuthorizationGrants.SingleAsync(g => g.Id == grantId);
            policyRow = await db.Policies.SingleAsync(p => p.PolicyId == grant.PolicyId && p.Version == grant.PolicyVersion);
            db.Policies.Remove(policyRow);
            await db.SaveChangesAsync();
        }

        var (step1Status, afterStep1, _) = await ReportStepAsync(worker, run.Id, new
        {
            stepIndex = 1,
            status = "completed",
            logText = "two",
            artifacts = Array.Empty<object>(),
            failureKind = (string?)null,
            failureReason = (string?)null,
            workerId = "worker-1",
            receipt = claim.Receipt,
        });
        // The step report itself succeeded — the run just did not complete.
        Assert.Equal(HttpStatusCode.OK, step1Status);
        Assert.Equal("RUNNING", afterStep1!.Status);
        Assert.True(afterStep1.C4SealPending);
        Assert.Contains("\"gate\":\"c4\"", afterStep1.GateDecisionsJson);
        Assert.Contains("\"outcome\":\"DENY\"", afterStep1.GateDecisionsJson);
        Assert.Contains("seal-refused", afterStep1.GateDecisionsJson);

        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var outbox = await db.OutboxRows
                .Where(o => o.AggregateId == run.Id.ToString() && o.EventType == "C4_COMPLETION_REFUSED")
                .ToListAsync();
            Assert.Single(outbox);
            Assert.Empty(await db.Capsules.Where(c => c.RunId == run.Id).ToListAsync());
        }

        // Repair the evidence (restore the policy row) and re-request the
        // seal: the refusal disappears only when the evidence is repaired
        // and verification passes.
        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            db.Policies.Add(policyRow);
            await db.SaveChangesAsync();
        }

        var seal = await requester.PostAsync($"/api/v2/runs/{run.Id}/seal", null);
        Assert.Equal(HttpStatusCode.OK, seal.StatusCode);
        var sealedRun = await requester.GetFromJsonAsync<RunResponse>($"/api/v2/runs/{run.Id}", JsonOptions);
        Assert.Equal("COMPLETED", sealedRun!.Status);
        Assert.False(sealedRun.C4SealPending);
        var capsule = await LoadCapsuleForRunAsync(run.Id);
        Assert.Equal("VERIFIED", (await requester.GetFromJsonAsync<CapsuleResponse>(
            $"/api/v2/capsules/{capsule.Id}", JsonOptions))!.VerificationStatus);
    }

    [Fact]
    public async Task ForgedSignature_FailsVerification()
    {
        var (requester, runId) = await CompleteTwoStepRunAsync("ac3-forge");
        var capsule = await LoadCapsuleForRunAsync(runId);

        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var stored = await db.Capsules.SingleAsync(c => c.Id == capsule.Id);
            var sig = stored.Signature;
            stored.Signature = sig[..10] + (sig[10] == 'A' ? 'B' : 'A') + sig[11..];
            await db.SaveChangesAsync();
        }

        var verify = await requester.PostAsync($"/api/v2/capsules/{capsule.Id}/verify", null);
        var verdict = JsonSerializer.Deserialize<VerifyResponse>(
            await verify.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("FAILED", verdict.Result);
        Assert.False(verdict.SignatureValid);
    }

    // ---- AC6: replay recomputes from stored records (no self-comparison) ----

    [Fact]
    public async Task Replay_TamperedStoredRecord_Fails_AndRepair_Restores()
    {
        var (requester, runId) = await CompleteTwoStepRunAsync("ac6");
        var capsule = await LoadCapsuleForRunAsync(runId);

        var verifyOk = await requester.PostAsync($"/api/v2/capsules/{capsule.Id}/verify", null);
        var okVerdict = JsonSerializer.Deserialize<VerifyResponse>(
            await verifyOk.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("VERIFIED", okVerdict.Result);
        Assert.True(okVerdict.ReplayMatches);

        // Tamper a STORED record (the mission's objective) — replay must
        // fail, proving it reads the store, not the capsule.
        string originalObjective;
        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var mission = await db.Missions.SingleAsync(m => m.Id == capsule.MissionId);
            originalObjective = mission.Objective;
            mission.Objective = "tampered objective";
            await db.SaveChangesAsync();
        }

        var verify = await requester.PostAsync($"/api/v2/capsules/{capsule.Id}/verify", null);
        var verdict = JsonSerializer.Deserialize<VerifyResponse>(
            await verify.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("FAILED", verdict.Result);
        Assert.False(verdict.ReplayMatches);

        // Repair the stored record: verification passes again.
        await using (var scope = _factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var mission = await db.Missions.SingleAsync(m => m.Id == capsule.MissionId);
            mission.Objective = originalObjective;
            await db.SaveChangesAsync();
        }

        var verifyRepaired = await requester.PostAsync($"/api/v2/capsules/{capsule.Id}/verify", null);
        var repaired = JsonSerializer.Deserialize<VerifyResponse>(
            await verifyRepaired.Content.ReadAsStringAsync(), JsonOptions)!;
        Assert.Equal("VERIFIED", repaired.Result);
        Assert.True(repaired.ReplayMatches);
    }

    // ---- AC9: verification attempts are durable (record + ledger + outbox, same transaction) ----

    [Fact]
    public async Task VerificationAttempts_WriteRecord_Ledger_Outbox_PerAttempt()
    {
        var (requester, runId) = await CompleteTwoStepRunAsync("ac9");
        var capsule = await LoadCapsuleForRunAsync(runId);

        async Task<(int Records, int Ledger, int Outbox)> CountsAsync()
        {
            await using var scope = _factory.Services.CreateAsyncScope();
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            return (
                await db.VerificationRecords.CountAsync(v => v.CapsuleId == capsule.Id),
                await db.LedgerEntries.CountAsync(e => e.AggregateId == capsule.Id.ToString()),
                await db.OutboxRows.CountAsync(o => o.AggregateId == capsule.Id.ToString()));
        }

        var before = await CountsAsync();
        await requester.PostAsync($"/api/v2/capsules/{capsule.Id}/verify", null);
        var afterOne = await CountsAsync();
        Assert.Equal(before.Records + 1, afterOne.Records);
        Assert.Equal(before.Ledger + 1, afterOne.Ledger);
        Assert.Equal(before.Outbox + 1, afterOne.Outbox);

        await requester.PostAsync($"/api/v2/capsules/{capsule.Id}/verify", null);
        var afterTwo = await CountsAsync();
        Assert.Equal(afterOne.Records + 1, afterTwo.Records);
        Assert.Equal(afterOne.Ledger + 1, afterTwo.Ledger);
        Assert.Equal(afterOne.Outbox + 1, afterTwo.Outbox);
    }

    // ---- AC4/AC5: no timestamped hash, no format-only check, no hardcoded verdict ----

    [Fact]
    public void NoHardcodedVerification_GrepOverR6Sources()
    {
        var dir = FindApiSourceDir();
        var serviceFiles = new[]
        {
            "MerkleService.cs", "EvidenceSigningService.cs", "CapsuleService.cs",
            "EvidenceVerificationService.cs", "C4EvaluationService.cs",
        };
        foreach (var file in serviceFiles)
        {
            var text = File.ReadAllText(Path.Combine(dir, "Services", file));
            Assert.DoesNotContain("verifySignatureFormat", text);
            Assert.DoesNotContain("Date.now()", text);
        }

        // The signing input contains no timestamp: the signing service
        // never touches DateTime at all.
        var signingText = File.ReadAllText(Path.Combine(dir, "Services", "EvidenceSigningService.cs"));
        Assert.DoesNotContain("DateTime", signingText);

        // No hardcoded 'VERIFIED' verdict in the verification path: the
        // only quoted "VERIFIED" literal is the conditional assignment
        // of the verdict computed from the checks.
        var verifyText = File.ReadAllText(Path.Combine(dir, "Services", "EvidenceVerificationService.cs"));
        var linesWithLiteral = verifyText
            .Split('\n')
            .Where(l => l.Contains("\"VERIFIED\""))
            .ToList();
        Assert.Single(linesWithLiteral);
        Assert.Contains("verified ? \"VERIFIED\" : \"FAILED\"", linesWithLiteral[0]);
    }

    private static string FindApiSourceDir()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null)
        {
            var candidate = Path.Combine(dir.FullName, "src", "MiniConcierge.Api");
            if (Directory.Exists(candidate) && File.Exists(Path.Combine(candidate, "MiniConcierge.Api.csproj")))
            {
                return candidate;
            }

            dir = dir.Parent;
        }

        throw new InvalidOperationException("Could not locate src/MiniConcierge.Api from the test output directory.");
    }

    // ---- Seal endpoint idempotency ----

    [Fact]
    public async Task SealEndpoint_IsIdempotent_SameCapsule()
    {
        var (requester, runId) = await CompleteTwoStepRunAsync("seal-idem");
        var first = await ListCapsulesAsync(requester, (await requester.GetFromJsonAsync<RunResponse>($"/api/v2/runs/{runId}", JsonOptions))!.MissionId);
        Assert.Single(first);

        var seal = await requester.PostAsync($"/api/v2/runs/{runId}/seal", null);
        Assert.Equal(HttpStatusCode.OK, seal.StatusCode);
        var second = await ListCapsulesAsync(requester, (await requester.GetFromJsonAsync<RunResponse>($"/api/v2/runs/{runId}", JsonOptions))!.MissionId);
        Assert.Single(second);
        Assert.Equal(first[0].CapsuleId, second[0].CapsuleId);
    }
}
