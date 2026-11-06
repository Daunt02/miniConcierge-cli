// Authorization receipt — the artifact miniGovern issues and the adapter verifies.
// "Verified" is defined by this contract (issuer, signature/chain, expiry,
// scope match) and attested by IAuthorizationReceiptVerifier. The verifier
// interface is a seam: this slice defines it, it implements nothing.

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// Evidence that miniGovern authorized a specific capability within a
/// specific scope and window. Opaque signature material travels with it;
/// interpretation belongs to the verifier, never to the adapter.
/// </summary>
public sealed record AuthorizationReceipt(
    AuthorizationId Id,
    string Issuer,
    DateTimeOffset IssuedAt,
    DateTimeOffset ExpiresAt,
    CapabilityId Capability,
    string Scope,
    string Signature);

/// <summary>
/// The contract for receipt verification. A receipt counts as "verified" iff:
/// <list type="bullet">
///   <item><description><b>Issuer</b> — issued by miniGovern (recognized issuer identity).</description></item>
///   <item><description><b>Signature/chain</b> — signature validates against the issuer's trust chain.</description></item>
///   <item><description><b>Expiry</b> — the current time is within [IssuedAt, ExpiresAt].</description></item>
///   <item><description><b>Scope match</b> — the requested capability and scope fall within the receipt's authorized scope (scope-narrowing only, §22–§23).</description></item>
/// </list>
/// The adapter never implements this; it receives a verifier (or a receipt
/// the kernel has already verified) and must not proceed otherwise.
/// </summary>
public interface IAuthorizationReceiptVerifier
{
    bool IsVerified(AuthorizationReceipt receipt);
}

/// <summary>
/// Thrown when construction of an <see cref="AuthorizedExecutionRequest"/>
/// is attempted with an unverified receipt. Contract-level failure signal.
/// </summary>
public sealed class UnauthorizedExecutionException : Exception
{
    public UnauthorizedExecutionException(string message)
        : base(message)
    {
    }
}
