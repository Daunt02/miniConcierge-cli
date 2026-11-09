using System.Text.Json;
using MiniConcierge.Api.Models;
using MiniConcierge.Api.Services;
using Xunit;

namespace MiniConcierge.Api.Tests;

/// <summary>
/// C1/C3 seam contract tests (R4-AC3/AC5/AC6/AC7/AC8/AC9). The seam's
/// contract tests are the port's acceptance target: each case is an
/// evaluator input with a recorded expected output. The implementation
/// under test is the minimal rules implementation — the seam, NOT the port.
/// </summary>
public sealed class AuthorizationEvaluatorTests
{
    private readonly GrantSigningService _signing;
    private readonly AuthorizationEvaluator _evaluator;

    public AuthorizationEvaluatorTests()
    {
        Environment.SetEnvironmentVariable("MINIGOVERN_ED25519_PRIVATE_KEY", GrantSigningTests.TestSeedBase64);
        Environment.SetEnvironmentVariable("MINIGOVERN_KEY_FILE", null);
        _signing = new GrantSigningService();
        _evaluator = new AuthorizationEvaluator(_signing);
    }

    private AuthorizationGrant SignedGrant(AuthorizationGrant grant)
    {
        // The issuance path signs AFTER the C1 ALLOW evaluation; these tests
        // replicate that order for the runtime (signed) grant.
        grant.KeyId = _signing.KeyId;
        grant.Signature = _signing.Sign(GrantSigningService.CanonicalGrantBody(grant));
        return grant;
    }

    [Fact]
    public void C1_ValidGrant_Allows()
    {
        var request = TestGrants.ApprovedRequest();
        var grant = SignedGrant(TestGrants.ValidGrant());
        var record = _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester());
        Assert.Equal("ALLOW", record.Outcome);
        Assert.Equal("grant-valid", record.ReasonCode);
        Assert.Equal(AuthorizationEvaluator.SeamVersion, record.EvaluatorVersion);
    }

    [Fact]
    public void C1_NoGrant_ReadOnly_Allows_Write_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        var policy = TestGrants.Policy();
        var principal = TestGrants.Requester();

        var readOnly = TestGrants.ApprovedRequest();
        readOnly.SideEffectClass = "READ_ONLY";
        Assert.Equal("ALLOW", _evaluator.EvaluateC1(readOnly, null, policy, principal).Outcome);

        Assert.Equal("grant-required", _evaluator.EvaluateC1(request, null, policy, principal).ReasonCode);

        var transact = TestGrants.ApprovedRequest();
        transact.SideEffectClass = "TRANSACT";
        Assert.Equal("grant-required", _evaluator.EvaluateC1(transact, null, policy, principal).ReasonCode);
    }

    [Fact]
    public void C1_ExpiredGrant_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        var grant = SignedGrant(TestGrants.ValidGrant());
        grant.ExpiresAtUtc = DateTime.UtcNow.AddMinutes(-1);
        grant.Signature = _signing.Sign(GrantSigningService.CanonicalGrantBody(grant));
        Assert.Equal("grant-expired", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_RevokedGrant_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        var grant = SignedGrant(TestGrants.ValidGrant());
        grant.IsRevoked = true;
        grant.Signature = _signing.Sign(GrantSigningService.CanonicalGrantBody(grant));
        Assert.Equal("grant-revoked", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_ForgedGrant_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        var grant = SignedGrant(TestGrants.ValidGrant());
        grant.Signature = _signing.Sign("""{"forged":true}""");
        Assert.Equal("bad-signature", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_GrantWithoutEvidence_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        var grant = SignedGrant(TestGrants.ValidGrant());
        grant.AuthorizationEvidenceJson = string.Empty;
        grant.Signature = _signing.Sign(GrantSigningService.CanonicalGrantBody(grant));
        Assert.Equal("missing-evidence", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_DualApprovalUnsatisfied_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        var grant = SignedGrant(TestGrants.ValidGrant());
        // One approval only (and the grant's dualApproval mirrors it).
        grant.DualApprovalJson = JsonSerializer.Serialize(
            new DualApproval(true, [new Approval(TestGrants.Approver1Id, DateTime.UtcNow)]));
        grant.Signature = _signing.Sign(GrantSigningService.CanonicalGrantBody(grant));
        Assert.Equal("dual-approval-unsatisfied", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_RequesterAsApprover_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        var grant = SignedGrant(TestGrants.ValidGrant());
        // One of the two "approvals" is the requester themself.
        grant.DualApprovalJson = JsonSerializer.Serialize(
            new DualApproval(true,
            [
                new Approval(TestGrants.RequesterId, DateTime.UtcNow),
                new Approval(TestGrants.Approver1Id, DateTime.UtcNow),
            ]));
        grant.Signature = _signing.Sign(GrantSigningService.CanonicalGrantBody(grant));
        Assert.Equal("dual-approval-unsatisfied", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_ForbiddenCapability_Denies_EvenWithGrant()
    {
        var request = TestGrants.ApprovedRequest();
        request.CapabilitiesJson = JsonSerializer.Serialize(new List<string> { "mission.delete" });
        var grant = SignedGrant(TestGrants.ValidGrant());
        grant.CapabilitiesJson = request.CapabilitiesJson;
        grant.Signature = _signing.Sign(GrantSigningService.CanonicalGrantBody(grant));
        Assert.Equal("forbidden-capability", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_Transact_Denies_WhenPolicyDisablesIt()
    {
        var request = TestGrants.ApprovedRequest();
        request.SideEffectClass = "TRANSACT";
        var grant = SignedGrant(TestGrants.ValidGrant());
        grant.PermittedSideEffect = "TRANSACT";
        grant.Signature = _signing.Sign(GrantSigningService.CanonicalGrantBody(grant));
        Assert.Equal("transact-disabled", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_CapabilityNotGranted_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        request.CapabilitiesJson = JsonSerializer.Serialize(new List<string> { "mission.approve", "mission.seal" });
        var grant = SignedGrant(TestGrants.ValidGrant());
        Assert.Equal("capability-not-granted", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_ResourceNotGranted_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        request.TargetResourcesJson = JsonSerializer.Serialize(new List<string> { "mission:other-mission" });
        var grant = SignedGrant(TestGrants.ValidGrant());
        Assert.Equal("resource-not-granted", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_PolicyVersionMismatch_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        var grant = SignedGrant(TestGrants.ValidGrant());
        var policy = TestGrants.Policy();
        policy.Version = 2;
        Assert.Equal("policy-version-mismatch", _evaluator.EvaluateC1(request, grant, policy, TestGrants.Requester()).ReasonCode);
    }

    [Fact]
    public void C1_NotGrantee_Denies()
    {
        var request = TestGrants.ApprovedRequest();
        var grant = SignedGrant(TestGrants.ValidGrant());
        var other = TestGrants.Requester();
        other.Id = Guid.NewGuid();
        Assert.Equal("not-grantee", _evaluator.EvaluateC1(request, grant, TestGrants.Policy(), other).ReasonCode);
    }

    [Fact]
    public void C3_SpecChange_Fails()
    {
        var mission = TestGrants.Mission();
        var grant = SignedGrant(TestGrants.ValidGrant());
        Assert.True(_evaluator.CheckC3(grant, mission, ledgerReachable: true));

        // The mission moves to spec v2: scope text changes, hash moves.
        mission.Scope = "changed spec";
        mission.SpecVersion = "v2";
        Assert.False(_evaluator.CheckC3(grant, mission, ledgerReachable: true));
    }

    [Fact]
    public void C3_LedgerUnreachable_Fails()
    {
        var mission = TestGrants.Mission();
        var grant = SignedGrant(TestGrants.ValidGrant());
        Assert.False(_evaluator.CheckC3(grant, mission, ledgerReachable: false));
    }

    [Fact]
    public void C3_RevokedGrant_Fails()
    {
        var mission = TestGrants.Mission();
        var grant = SignedGrant(TestGrants.ValidGrant());
        grant.IsRevoked = true;
        Assert.False(_evaluator.CheckC3(grant, mission, ledgerReachable: true));
    }

    [Fact]
    public void Issuance_Evaluation_Allows_Candidate_And_ProducesEvidence()
    {
        // The issuance path: candidate grant (unsigned, evidence pending)
        // evaluated with forIssuance=true; the record becomes the evidence.
        var request = TestGrants.ApprovedRequest();
        var candidate = TestGrants.ValidGrant();
        candidate.Signature = string.Empty;
        candidate.AuthorizationEvidenceJson = string.Empty;
        var record = _evaluator.EvaluateC1(request, candidate, TestGrants.Policy(), TestGrants.Requester(), forIssuance: true);
        Assert.Equal("ALLOW", record.Outcome);
        Assert.NotEqual(Guid.Empty, record.EvaluationId);
        Assert.False(string.IsNullOrWhiteSpace(record.InputsDigest));
    }
}
