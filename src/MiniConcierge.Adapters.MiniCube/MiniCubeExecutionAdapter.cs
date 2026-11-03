// The miniCube execution adapter vertical — §12/§13.
// Implements IExecutionPort against the live cubed supervisor protocol via
// the transport seam (§13: local process today, swappable tomorrow).
//
// What the adapter does: verify (re-attest the bound receipt), translate
// (kernel ExecutionRequest → cubed workload envelope), transport (submit via
// ICubedTransport), observe (map cubed's govern() outcome to a submission
// or a fail-closed refusal).
//
// What the adapter never does (§45, §8): create receipts, manufacture
// authorization, widen scope, override cubed's govern() decision, retry a
// refused submission, or claim mission verification.

using System.Collections.Concurrent;
using MiniConcierge.Kernel.Contracts;

namespace MiniConcierge.Adapters.MiniCube;

/// <summary>
/// Execution adapter for the miniCube (cubed) supervisor.
/// </summary>
public sealed class MiniCubeExecutionAdapter : IExecutionPort
{
    private readonly IAuthorizationReceiptVerifier _verifier;
    private readonly CapabilityGrant _grant;
    private readonly ICubedTransport _transport;

    // Idempotency store: key → in-flight or completed submission.
    // Instance-scoped: the adapter never touches mission state outside the
    // request it was given (§44: cannot access unrelated mission state).
    private readonly ConcurrentDictionary<string, Lazy<Task<ExecutionSubmission>>> _submissions = new();

    public MiniCubeExecutionAdapter(
        IAuthorizationReceiptVerifier verifier,
        CapabilityGrant grant,
        ICubedTransport transport)
    {
        ArgumentNullException.ThrowIfNull(verifier);
        ArgumentNullException.ThrowIfNull(grant);
        ArgumentNullException.ThrowIfNull(transport);
        _verifier = verifier;
        _grant = grant;
        _transport = transport;
    }

    /// <summary>The adapter's declarative manifest (§7).</summary>
    public static AdapterManifest Manifest => MiniCubeAdapterManifest.Create();

    public ValueTask<ExecutionSubmission> SubmitAsync(
        AuthorizedExecutionRequest request,
        CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(request);

        // 1. The adapter VERIFIES the bound receipt (re-attestation at the
        //    execution boundary). It never creates one: there is no issuance
        //    path anywhere in this assembly.
        if (!_verifier.IsVerified(request.Receipt))
        {
            throw new UnauthorizedExecutionException(
                $"AuthorizationReceipt '{request.Receipt.Id.Value}' failed " +
                "re-attestation at the execution boundary; submission refused.");
        }

        // 2. Idempotency (§17): the same key resolves to the stored
        //    submission. Lazy<Task<>> makes concurrent duplicates collapse
        //    onto a single transport invocation.
        var lazy = _submissions.GetOrAdd(
            request.IdempotencyKey.Value,
            _ => new Lazy<Task<ExecutionSubmission>>(
                () => SubmitInnerAsync(request, cancellationToken),
                LazyThreadSafetyMode.ExecutionAndPublication));

        return new ValueTask<ExecutionSubmission>(lazy.Value);
    }

    private async Task<ExecutionSubmission> SubmitInnerAsync(
        AuthorizedExecutionRequest request,
        CancellationToken cancellationToken)
    {
        var key = request.IdempotencyKey.Value;
        try
        {
            // 3. Translate (scope check inside: grant coverage enforced,
            //    unknown operations throw rather than inferring capabilities).
            var envelope = CubedWorkloadTranslator.Translate(request, _grant);
            var json = CubedWorkloadTranslator.ToJson(envelope);

            // 4. Transport. Single attempt: the adapter never retries
            //    internally (retries are DAG-owned, §17).
            var result = await _transport
                .AdmitAsync(json, cancellationToken)
                .ConfigureAwait(false);

            // 5. Fail-closed: cubed's govern() decision is final. DENY /
            //    REVIEW / REFUSED surface as an exception carrying cubed's
            //    reasons; the adapter never overrides them (§45).
            if (result.Outcome != CubedDecisionOutcome.Allow)
            {
                throw new CubedSubmissionRefusedException(result);
            }

            return new ExecutionSubmission(
                Id: new SubmissionId($"cubed:{result.DecisionId}"),
                AuthorizationId: request.Receipt.Id,
                IdempotencyKey: request.IdempotencyKey,
                SubmittedAt: DateTimeOffset.UtcNow);
        }
        catch
        {
            // Do not memoize failures: a refused submission may be
            // re-presented (a retry is a new attempt at the caller, which
            // will be re-refused by cubed if the decision stands).
            _submissions.TryRemove(key, out _);
            throw;
        }
    }
}
