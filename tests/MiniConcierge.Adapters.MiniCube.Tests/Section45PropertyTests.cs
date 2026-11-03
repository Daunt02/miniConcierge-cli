// AC3 — §45: the adapter may translate/transport/observe/realize; it may
// not change the authority, scope, lifecycle, or semantic identity of the
// work it receives.
//   InputSemanticIdentity = OutputSemanticIdentity
//   OutputScope ⊆ InputAuthorizedScope
//   OutputAuthority ≤ InputAuthority
//   AdapterCapability ≠ Authorization; AdapterSuccess ≠ MissionVerification;
//   ProviderSuccess ≠ KernelSuccess.

using System.Reflection;
using MiniConcierge.Kernel.Contracts;
using Xunit;

namespace MiniConcierge.Adapters.MiniCube.Tests;

public sealed class Section45PropertyTests
{
    [Fact]
    public void OutputScope_SubsetOf_InputAuthorizedScope()
    {
        // The grant narrows to "sense"; the translated envelope must carry
        // exactly the declared mapping for it — no more, no less.
        var request = TestFixtures.Authorized(capability: "sense.cap");
        var grant = TestFixtures.Grant(capability: "sense.cap", operation: "sense");

        var envelope = CubedWorkloadTranslator.Translate(request, grant);

        Assert.Equal(new[] { "sense." }, envelope.Capabilities);
    }

    [Fact]
    public void SemanticIdentity_PreservedAcrossTranslation()
    {
        // The envelope identifies the same work: mission/slice/capability
        // survive translation; the artifact digest is a pure function of
        // the request content (identity rule: content hash is the identity).
        var request = TestFixtures.Authorized();
        var envelope = CubedWorkloadTranslator.Translate(request, TestFixtures.Grant());

        Assert.Contains(request.Request.MissionId.Value, envelope.Workload);
        Assert.Contains(request.Request.SliceId.Value, envelope.Workload);
        Assert.Equal(
            CubedWorkloadTranslator.ArtifactDigest(request),
            envelope.Artifact);
    }

    [Fact]
    public void AdapterCapability_Neq_Authorization()
    {
        // The adapter's capability (translating/submitting) is not an
        // authorization: no member grants, issues, or mints authority.
        var forbidden = new[] { "Grant", "Issue", "Mint", "Authorize", "Sign" };
        var members = typeof(MiniCubeExecutionAdapter).GetMembers(
            BindingFlags.Public | BindingFlags.NonPublic |
            BindingFlags.Instance | BindingFlags.Static);

        Assert.DoesNotContain(members,
            m => forbidden.Any(f => m.Name.Contains(f, StringComparison.Ordinal)));
    }

    [Fact]
    public async Task AdapterSuccess_Neq_MissionVerification()
    {
        // A successful submission is cubed's acceptance, not a mission
        // verification claim: the submission carries the provider's decision
        // id and exposes no VERIFIED state.
        var adapter = TestFixtures.Adapter();
        var submission = await adapter
            .SubmitAsync(TestFixtures.Authorized(), CancellationToken.None);

        Assert.StartsWith("cubed:", submission.Id.Value);

        Assert.DoesNotContain(
            typeof(ExecutionSubmission).GetProperties(),
            p => p.Name.Contains("Verif", StringComparison.Ordinal)
                 || p.Name.Contains("Success", StringComparison.Ordinal));
    }

    [Fact]
    public void ProviderSuccess_Neq_KernelSuccess()
    {
        // Provider outcomes live in the adapter's cubed namespace; the kernel
        // contracts assembly has no knowledge of them (one-way dependency).
        Assert.Equal(
            "MiniConcierge.Adapters.MiniCube",
            typeof(CubedDecisionOutcome).Namespace);

        var contractsAssembly = typeof(IExecutionPort).Assembly;
        var referenced = contractsAssembly.GetReferencedAssemblies()
            .Select(a => a.Name);
        Assert.DoesNotContain(referenced, n => n is not null && n.Contains("Adapters"));
    }

    [Fact]
    public async Task CubedDeny_DoesNotBecomeKernelAcceptance()
    {
        // OutputAuthority ≤ InputAuthority: cubed's DENY is surfaced as a
        // refusal, never reinterpreted into an acceptance.
        var adapter = TestFixtures.Adapter(
            transport: new StubCubedTransport(StubCubedTransport.Deny()));

        var ex = await Assert.ThrowsAsync<CubedSubmissionRefusedException>(() =>
            adapter.SubmitAsync(TestFixtures.Authorized(), CancellationToken.None).AsTask());

        Assert.Equal(CubedDecisionOutcome.Deny, ex.Result.Outcome);
    }
}
