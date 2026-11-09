using System.Text;
using MiniConcierge.Api.Models;
using Org.BouncyCastle.Crypto.Parameters;
using Org.BouncyCastle.Crypto.Signers;

namespace MiniConcierge.Api.Services;

/// <summary>
/// R4 Ed25519 signing service (slice decision — see README.md).
/// Mechanism: BouncyCastle.Cryptography 2.7.0 (<c>Ed25519Signer</c>),
/// restored from the local NuGet cache. Real Ed25519; no timestamp in the
/// signature input; verifiable by any consumer against miniGovern's public
/// key. The private key comes from env/user-secrets ONLY (never committed,
/// never in logs): <c>MINIGOVERN_ED25519_PRIVATE_KEY</c> (base64 32-byte
/// seed) or <c>MINIGOVERN_KEY_FILE</c> (path to a file holding that base64
/// seed). If neither is set, the service fails fast at startup — a missing
/// key is a provisioning error, not a reason to generate an ephemeral key
/// (an ephemeral key would break signature verification across restarts).
/// </summary>
public sealed class GrantSigningService
{
    public const string Issuer = "miniGovern";

    /// <summary>Base64 public key (32 bytes), derived from the private key.</summary>
    public string PublicKeyBase64 { get; }

    /// <summary>Key id, derived from the public key: "ed25519-" + first 16 hex of SHA-256(pubkey).</summary>
    public string KeyId { get; }

    private readonly Ed25519PrivateKeyParameters _privateKey;
    private readonly Ed25519PublicKeyParameters _publicKey;

    public GrantSigningService()
    {
        var seedBase64 = Environment.GetEnvironmentVariable("MINIGOVERN_ED25519_PRIVATE_KEY");
        if (string.IsNullOrWhiteSpace(seedBase64))
        {
            var keyFile = Environment.GetEnvironmentVariable("MINIGOVERN_KEY_FILE");
            if (!string.IsNullOrWhiteSpace(keyFile) && File.Exists(keyFile))
            {
                seedBase64 = File.ReadAllText(keyFile).Trim();
            }
        }

        if (string.IsNullOrWhiteSpace(seedBase64))
        {
            throw new InvalidOperationException(
                "No miniGovern Ed25519 key configured. Set MINIGOVERN_ED25519_PRIVATE_KEY " +
                "(base64 32-byte seed) or MINIGOVERN_KEY_FILE (path to a file holding it). " +
                "See src/MiniConcierge.Api/README.md for key generation. The API will not " +
                "start without a signing key — an ephemeral key would break signature " +
                "verification across restarts.");
        }

        var seed = Convert.FromBase64String(seedBase64);
        if (seed.Length != 32)
        {
            throw new InvalidOperationException(
                "MINIGOVERN_ED25519_PRIVATE_KEY must be base64 of a 32-byte Ed25519 seed.");
        }

        _privateKey = new Ed25519PrivateKeyParameters(seed, 0);
        _publicKey = _privateKey.GeneratePublicKey();
        var publicKeyBytes = _publicKey.GetEncoded();
        PublicKeyBase64 = Convert.ToBase64String(publicKeyBytes);
        KeyId = "ed25519-" + Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(publicKeyBytes)).ToLowerInvariant()[..16];
    }

    /// <summary>
    /// The canonical grant body that is signed (§3.4). Fixed field set,
    /// canonical JSON — no timestamp is added beyond the body's own
    /// <c>issuedAt</c>/<c>expiresAt</c> fields, and the signature itself,
    /// revocation state, and derived status are NOT part of the signed body
    /// (revocation is a state check on the stored row, not a signature
    /// matter). Any consumer can recompute this from a stored grant row.
    /// </summary>
    public static string CanonicalGrantBody(AuthorizationGrant grant)
    {
        return CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["id"] = grant.Id.ToString(),
            ["requestId"] = grant.RequestId.ToString(),
            ["missionId"] = grant.MissionId.ToString(),
            ["grantedTo"] = grant.GrantedTo.ToString(),
            ["issuedBy"] = grant.IssuedBy.ToString(),
            ["issuer"] = grant.Issuer,
            ["keyId"] = grant.KeyId,
            ["issuedAt"] = CanonicalJson.FormatTimestamp(grant.IssuedAtUtc),
            ["expiresAt"] = CanonicalJson.FormatTimestamp(grant.ExpiresAtUtc),
            ["capabilities"] = grant.Capabilities,
            ["permittedSideEffect"] = grant.PermittedSideEffect,
            ["consentVersion"] = grant.ConsentVersion,
            ["policyId"] = grant.PolicyId,
            ["policyVersion"] = grant.PolicyVersion,
            ["targetResources"] = grant.TargetResources,
            ["specHash"] = grant.SpecHash,
            ["specVersion"] = grant.SpecVersion,
            ["authorizationEvidence"] = grant.AuthorizationEvidence is null
                ? null
                : new Dictionary<string, object?>
                {
                    ["evaluationId"] = grant.AuthorizationEvidence.EvaluationId.ToString(),
                    ["evaluatorVersion"] = grant.AuthorizationEvidence.EvaluatorVersion,
                    ["inputsDigest"] = grant.AuthorizationEvidence.InputsDigest,
                    ["reasonCode"] = grant.AuthorizationEvidence.ReasonCode,
                    ["decidedAt"] = CanonicalJson.FormatTimestamp(grant.AuthorizationEvidence.DecidedAtUtc),
                },
            ["dualApproval"] = grant.DualApproval is null
                ? null
                : new Dictionary<string, object?>
                {
                    ["required"] = grant.DualApproval.Required,
                    ["approvals"] = grant.DualApproval.Approvals
                        .Select(a => new Dictionary<string, object?>
                        {
                            ["approverPrincipalId"] = a.ApproverPrincipalId.ToString(),
                            ["decidedAt"] = CanonicalJson.FormatTimestamp(a.DecidedAtUtc),
                        })
                        .ToList(),
                },
        });
    }

    /// <summary>Signs a canonical body; returns the base64 signature.</summary>
    public string Sign(string canonicalBody)
    {
        var bytes = Encoding.UTF8.GetBytes(canonicalBody);
        var signer = new Ed25519Signer();
        signer.Init(forSigning: true, _privateKey);
        signer.BlockUpdate(bytes, 0, bytes.Length);
        return Convert.ToBase64String(signer.GenerateSignature());
    }

    /// <summary>Verifies a base64 signature over a canonical body.</summary>
    public bool Verify(string canonicalBody, string signatureBase64)
    {
        byte[] signature;
        try
        {
            signature = Convert.FromBase64String(signatureBase64);
        }
        catch (FormatException)
        {
            return false;
        }

        if (signature.Length != 64)
        {
            return false;
        }

        var bytes = Encoding.UTF8.GetBytes(canonicalBody);
        var signer = new Ed25519Signer();
        signer.Init(forSigning: false, _publicKey);
        signer.BlockUpdate(bytes, 0, bytes.Length);
        return signer.VerifySignature(signature);
    }

    /// <summary>Verifies the stored signature on a grant row.</summary>
    public bool VerifyGrant(AuthorizationGrant grant) =>
        Verify(CanonicalGrantBody(grant), grant.Signature);
}
