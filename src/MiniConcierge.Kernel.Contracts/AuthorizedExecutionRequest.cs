// The type-level authorization boundary — §12.
// There is deliberately NO public constructor and NO factory overload that
// accepts a bare ExecutionRequest. The single construction path requires a
// verified AuthorizationReceipt (attested via IAuthorizationReceiptVerifier).
// This is what makes "the adapter cannot submit arbitrary work" a compile-time
// property rather than a convention.

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// An execution request bound to a verified authorization receipt.
/// The only way to obtain an instance is
/// <see cref="FromVerifiedReceipt(ExecutionRequest, AuthorizationReceipt, IdempotencyKey, IAuthorizationReceiptVerifier)"/>.
/// </summary>
public sealed class AuthorizedExecutionRequest
{
    private AuthorizedExecutionRequest(
        ExecutionRequest request,
        AuthorizationReceipt receipt,
        IdempotencyKey idempotencyKey)
    {
        Request = request;
        Receipt = receipt;
        IdempotencyKey = idempotencyKey;
    }

    public ExecutionRequest Request { get; }

    public AuthorizationReceipt Receipt { get; }

    public IdempotencyKey IdempotencyKey { get; }

    /// <summary>
    /// The single construction path. The verifier must attest the receipt;
    /// otherwise an <see cref="UnauthorizedExecutionException"/> is thrown
    /// and no instance comes into existence.
    /// </summary>
    /// <exception cref="ArgumentNullException">Any argument is null.</exception>
    /// <exception cref="UnauthorizedExecutionException">The receipt is not verified.</exception>
    public static AuthorizedExecutionRequest FromVerifiedReceipt(
        ExecutionRequest request,
        AuthorizationReceipt receipt,
        IdempotencyKey idempotencyKey,
        IAuthorizationReceiptVerifier verifier)
    {
        ArgumentNullException.ThrowIfNull(request);
        ArgumentNullException.ThrowIfNull(receipt);
        ArgumentNullException.ThrowIfNull(idempotencyKey);
        ArgumentNullException.ThrowIfNull(verifier);

        if (!verifier.IsVerified(receipt))
        {
            throw new UnauthorizedExecutionException(
                $"AuthorizationReceipt '{receipt.Id.Value}' failed verification; " +
                "an AuthorizedExecutionRequest cannot be constructed from it.");
        }

        return new AuthorizedExecutionRequest(request, receipt, idempotencyKey);
    }
}
