using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Models;
using MiniConcierge.Kernel.Contracts;

namespace MiniConcierge.Api.Services;

/// <summary>
/// Grant ↔ Receipt relationship (R4, defined here, not left ambiguous):
/// the grant is the issuance record (durable, in Postgres, signed by
/// miniGovern) — it is the authority. The receipt is the execution-time
/// artifact DERIVED from a valid grant at dispatch/claim time. The receipt
/// is NEVER the authority: a receipt without a stored, valid grant behind
/// it verifies as false. The port slice and R5 adopt this mapping by
/// reference.
/// </summary>
public sealed class AuthorizationReceiptService
{
    private readonly AppDbContext _db;
    private readonly GrantSigningService _signing;

    public AuthorizationReceiptService(AppDbContext db, GrantSigningService signing)
    {
        _db = db;
        _signing = signing;
    }

    /// <summary>
    /// Derives the execution-time receipt from a valid stored grant, for one
    /// capability of the grant. A receipt is per-capability: the capability
    /// being exercised is named by the caller and must be within the grant.
    /// </summary>
    public AuthorizationReceipt DeriveReceipt(AuthorizationGrant grant, string capability)
    {
        if (!grant.Capabilities.Contains(capability))
        {
            throw new UnauthorizedExecutionException(
                $"Capability '{capability}' is not within grant {grant.Id}.");
        }

        return new AuthorizationReceipt(
            new AuthorizationId(grant.Id.ToString()),
            GrantSigningService.Issuer,
            new DateTimeOffset(grant.IssuedAtUtc, TimeSpan.Zero),
            new DateTimeOffset(grant.ExpiresAtUtc, TimeSpan.Zero),
            new CapabilityId(capability),
            CanonicalJson.Stringify(grant.TargetResources),
            grant.Signature);
    }

    /// <summary>
    /// The verifier: issuer = miniGovern, signature verifies against the
    /// public key, expiry holds, and the receipt's scope narrows (never
    /// expands) the stored grant's scope. A receipt with no stored, valid
    /// grant behind it verifies as false.
    /// </summary>
    public sealed class AuthorizationReceiptVerifier : IAuthorizationReceiptVerifier
    {
        private readonly IServiceScopeFactory _scopeFactory;
        private readonly GrantSigningService _signing;

        public AuthorizationReceiptVerifier(IServiceScopeFactory scopeFactory, GrantSigningService signing)
        {
            _scopeFactory = scopeFactory;
            _signing = signing;
        }

        public bool IsVerified(AuthorizationReceipt receipt)
        {
            if (receipt.Issuer != GrantSigningService.Issuer)
            {
                return false;
            }

            if (!Guid.TryParse(receipt.Id.Value, out var grantId))
            {
                return false;
            }

            // The contract's verifier interface is synchronous; the stored
            // grant must be read from Postgres, so the async query is
            // awaited synchronously here (documented, slice-local).
            using var scope = _scopeFactory.CreateScope();
            var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
            var grant = db.AuthorizationGrants
                .AsNoTracking()
                .FirstOrDefault(g => g.Id == grantId);
            if (grant is null || grant.IsRevoked)
            {
                return false;
            }

            var now = DateTime.UtcNow;
            if (now < grant.IssuedAtUtc || now > grant.ExpiresAtUtc)
            {
                return false;
            }

            // The receipt carries the grant's signature (derivation copies
            // it); the verifier must verify THE RECEIPT's signature against
            // the public key (scope §"Grant ↔ Receipt": "signature against
            // the public key"), not only the stored grant's. The receipt's
            // signature validates over the stored grant's canonical body —
            // the body it derives from. A receipt whose signature was
            // replaced (even with a valid signature over other bytes)
            // fails here. The stored grant's own signature is also
            // re-verified: a receipt for a corrupted grant verifies false.
            if (!_signing.VerifyGrant(grant))
            {
                return false;
            }

            if (!_signing.Verify(GrantSigningService.CanonicalGrantBody(grant), receipt.Signature))
            {
                return false;
            }

            // Scope-narrowing only: the receipt's capability must be within
            // the grant's capabilities, and its resources within the grant's
            // target resources.
            if (!grant.Capabilities.Contains(receipt.Capability.Value))
            {
                return false;
            }

            List<string> receiptResources;
            try
            {
                receiptResources = System.Text.Json.JsonSerializer
                    .Deserialize<List<string>>(receipt.Scope) ?? [];
            }
            catch (System.Text.Json.JsonException)
            {
                return false;
            }

            if (!receiptResources.All(r => grant.TargetResources.Contains(r)))
            {
                return false;
            }

            return true;
        }
    }
}
