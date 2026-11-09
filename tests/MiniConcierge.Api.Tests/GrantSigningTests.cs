using System.Text.Json;
using MiniConcierge.Api.Models;
using MiniConcierge.Api.Services;
using Xunit;

namespace MiniConcierge.Api.Tests;

/// <summary>
/// Ed25519 signing tests (R4-AC5). Real BouncyCastle Ed25519; the test key
/// is a fixed seed (bytes 1..32) so results are deterministic. The seed is a
/// TEST key only — it never leaves the test project.
/// </summary>
public sealed class GrantSigningTests
{
    public const string TestSeedBase64 = "AQIDBAUGBwgJCgsMDQ4PEBESExQVFhcYGRobHB0eHyA=";

    private static GrantSigningService SigningWithTestKey()
    {
        Environment.SetEnvironmentVariable("MINIGOVERN_ED25519_PRIVATE_KEY", TestSeedBase64);
        Environment.SetEnvironmentVariable("MINIGOVERN_KEY_FILE", null);
        return new GrantSigningService();
    }

    [Fact]
    public void Sign_Then_Verify_RoundTrips()
    {
        var signing = SigningWithTestKey();
        var body = """{"a":1,"b":"x"}""";
        var signature = signing.Sign(body);
        Assert.Equal(88, signature.Length); // base64 of 64 bytes
        Assert.True(signing.Verify(body, signature));
    }

    [Fact]
    public void Verify_TamperedSignature_Fails()
    {
        var signing = SigningWithTestKey();
        var body = """{"a":1,"b":"x"}""";
        var signature = signing.Sign(body);
        var tampered = signature[..10] + (signature[10] == 'A' ? 'B' : 'A') + signature[11..];
        Assert.False(signing.Verify(body, tampered));
    }

    [Fact]
    public void Verify_TamperedBody_Fails()
    {
        var signing = SigningWithTestKey();
        var body = """{"a":1,"b":"x"}""";
        var signature = signing.Sign(body);
        Assert.False(signing.Verify("""{"a":1,"b":"y"}""", signature));
    }

    [Fact]
    public void Verify_GarbageSignature_Fails()
    {
        var signing = SigningWithTestKey();
        Assert.False(signing.Verify("""{"a":1}""", "not-base64!!"));
        Assert.False(signing.Verify("""{"a":1}""", Convert.ToBase64String(new byte[10])));
    }

    [Fact]
    public void KeyId_And_PublicKey_AreStable()
    {
        var first = SigningWithTestKey();
        var second = SigningWithTestKey();
        Assert.Equal(first.PublicKeyBase64, second.PublicKeyBase64);
        Assert.Equal(first.KeyId, second.KeyId);
        Assert.StartsWith("ed25519-", first.KeyId);
        Assert.Equal(44, first.PublicKeyBase64.Length); // base64 of 32 bytes
    }

    [Fact]
    public void CanonicalGrantBody_IsDeterministic_AndExcludesSignatureAndRevocation()
    {
        var grant = TestGrants.ValidGrant();
        var first = GrantSigningService.CanonicalGrantBody(grant);
        var second = GrantSigningService.CanonicalGrantBody(grant);
        Assert.Equal(first, second);
        Assert.DoesNotContain("signature", first, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("isRevoked", first, StringComparison.OrdinalIgnoreCase);

        // The same grant re-signed verifies; a grant whose signed fields
        // changed does not verify against the old signature.
        var signing = SigningWithTestKey();
        grant.Signature = signing.Sign(first);
        Assert.True(signing.VerifyGrant(grant));
        grant.CapabilitiesJson = JsonSerializer.Serialize(new List<string> { "mission.other" });
        Assert.False(signing.VerifyGrant(grant));
    }
}

/// <summary>Shared grant/request/policy fixtures for the seam tests.</summary>
internal static class TestGrants
{
    public static readonly Guid MissionId = Guid.Parse("33333333-3333-3333-3333-333333333333");
    public static readonly Guid RequesterId = Guid.Parse("11111111-1111-1111-1111-111111111111");
    public static readonly Guid Approver1Id = Guid.Parse("55555555-5555-5555-5555-555555555555");
    public static readonly Guid Approver2Id = Guid.Parse("66666666-6666-6666-6666-666666666666");

    public static Mission Mission() => new()
    {
        Id = MissionId,
        Objective = "Test mission",
        Scope = "test",
        AcceptanceCriteria = "done",
        Status = "Created",
        CreatedAtUtc = DateTime.UtcNow,
        UpdatedAtUtc = DateTime.UtcNow,
        SpecVersion = "v1",
    };

    public static Principal Requester() => new()
    {
        Id = RequesterId,
        DisplayName = "requester",
        TenantId = "tenant-a",
        Roles = ["requester"],
        AuthMethod = "dev-bootstrap",
        SessionTokenHash = "test",
        AuthenticatedAtUtc = DateTime.UtcNow,
        SessionExpiresAtUtc = DateTime.UtcNow.AddHours(8),
        CreatedAtUtc = DateTime.UtcNow,
        UpdatedAtUtc = DateTime.UtcNow,
    };

    public static Policy Policy() => new()
    {
        Id = Guid.NewGuid(),
        PolicyId = MiniGovernService.BaselinePolicyId,
        Version = 1,
        PolicyHash = CanonicalJson.Sha256Hex("policy:sec-baseline-c0c4-ratified"),
        EvaluatorVersionsJson = JsonSerializer.Serialize(new Dictionary<string, string>
        {
            ["C0"] = AuthorizationEvaluator.SeamVersion,
            ["C1"] = AuthorizationEvaluator.SeamVersion,
            ["C2"] = AuthorizationEvaluator.SeamVersion,
            ["C3"] = AuthorizationEvaluator.SeamVersion,
            ["C4"] = AuthorizationEvaluator.SeamVersion,
        }),
        ForbiddenCapabilitiesJson = JsonSerializer.Serialize(new List<string> { "mission.delete", "system.admin" }),
        TransactEnabled = false,
        IsActive = true,
        CreatedAtUtc = DateTime.UtcNow,
    };

    public static AuthorizationRequest ApprovedRequest() => new()
    {
        Id = Guid.Parse("44444444-4444-4444-4444-444444444444"),
        MissionId = MissionId,
        PrincipalId = RequesterId,
        CapabilitiesJson = JsonSerializer.Serialize(new List<string> { "mission.approve", "mission.execute" }),
        SideEffectClass = "WRITE",
        TargetResourcesJson = JsonSerializer.Serialize(new List<string> { $"mission:{MissionId}" }),
        RiskLevel = "MEDIUM",
        Status = "APPROVED",
        RequestedAtUtc = DateTime.UtcNow.AddMinutes(-5),
        DecidedAtUtc = DateTime.UtcNow.AddMinutes(-1),
        DecidedBy = Approver1Id,
        ValidUntilUtc = DateTime.UtcNow.AddHours(1),
        ConsentVersion = 1,
        PolicyId = MiniGovernService.BaselinePolicyId,
        PolicyVersion = 1,
        DualApprovalRequired = true,
        ApprovalsJson = JsonSerializer.Serialize(new List<Approval>
        {
            new(Approver1Id, DateTime.UtcNow.AddMinutes(-2)),
            new(Approver2Id, DateTime.UtcNow.AddMinutes(-1)),
        }),
        SpecHash = Mission().ComputeSpecHash(),
        SpecVersion = "v1",
    };

    public static AuthorizationGrant ValidGrant()
    {
        var request = ApprovedRequest();
        var mission = Mission();
        var now = DateTime.UtcNow;
        var grant = new AuthorizationGrant
        {
            Id = Guid.Parse("22222222-2222-2222-2222-222222222222"),
            RequestId = request.Id,
            MissionId = MissionId,
            GrantedTo = RequesterId,
            IssuedBy = Approver1Id,
            Issuer = GrantSigningService.Issuer,
            KeyId = "ed25519-test",
            Signature = string.Empty,
            IssuedAtUtc = now.AddMinutes(-1),
            ExpiresAtUtc = now.AddHours(24),
            CapabilitiesJson = request.CapabilitiesJson,
            PermittedSideEffect = "WRITE",
            ConsentVersion = 1,
            IsRevoked = false,
            PolicyId = MiniGovernService.BaselinePolicyId,
            PolicyVersion = 1,
            TargetResourcesJson = request.TargetResourcesJson,
            SpecHash = mission.ComputeSpecHash(),
            SpecVersion = "v1",
            AuthorizationEvidenceJson = JsonSerializer.Serialize(new AuthorizationEvidence(
                Guid.NewGuid(),
                AuthorizationEvaluator.SeamVersion,
                "inputs-digest-test",
                "grant-valid",
                now)),
            DualApprovalJson = JsonSerializer.Serialize(
                new DualApproval(true, request.Approvals)),
        };
        return grant;
    }
}
