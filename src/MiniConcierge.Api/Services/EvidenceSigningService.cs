using System.Text;
using Org.BouncyCastle.Crypto.Parameters;
using Org.BouncyCastle.Crypto.Signers;

namespace MiniConcierge.Api.Services;

/// <summary>
/// R6 Ed25519 signing service for evidence capsules (slice decision —
/// see README.md). Mechanism: REUSE R4's mechanism —
/// BouncyCastle.Cryptography 2.7.0 (<c>Ed25519Signer</c>), the same
/// primitive R4 proved for grants (offline 5/5). The capsule-signing key
/// is a DISTINCT key from miniGovern's grant-signing key: distinct
/// <c>keyId</c> (default <c>minievidence-ed25519-primary</c>, from
/// <c>Evidence:KeyId</c> config), distinct key material, from
/// env/user-secrets ONLY (never committed, never in logs):
/// <c>MINIEVIDENCE_ED25519_PRIVATE_KEY</c> (base64 32-byte seed) or
/// <c>MINIEVIDENCE_KEY_FILE</c> (path to a file holding that base64
/// seed). If neither is set, the service fails fast at startup — a
/// missing key is a provisioning error, not a reason to generate an
/// ephemeral key (an ephemeral key would break signature verification
/// across restarts). No timestamp appears in any signature input: the
/// signed payload is the capsule digest only (Ed25519 is deterministic —
/// signing the same digest twice yields the same signature).
/// </summary>
public sealed class EvidenceSigningService
{
    /// <summary>Default evidence key id (config Evidence:KeyId overrides).</summary>
    public const string DefaultKeyId = "minievidence-ed25519-primary";

    /// <summary>Base64 public key (32 bytes), derived from the private key.</summary>
    public string PublicKeyBase64 { get; }

    /// <summary>Key id for this evidence key (distinct from the grant-signing key id).</summary>
    public string KeyId { get; }

    private readonly Ed25519PrivateKeyParameters _privateKey;
    private readonly Ed25519PublicKeyParameters _publicKey;

    public EvidenceSigningService(IConfiguration configuration)
    {
        KeyId = configuration.GetValue("Evidence:KeyId", DefaultKeyId) ?? DefaultKeyId;

        var seedBase64 = Environment.GetEnvironmentVariable("MINIEVIDENCE_ED25519_PRIVATE_KEY");
        if (string.IsNullOrWhiteSpace(seedBase64))
        {
            var keyFile = Environment.GetEnvironmentVariable("MINIEVIDENCE_KEY_FILE");
            if (!string.IsNullOrWhiteSpace(keyFile) && File.Exists(keyFile))
            {
                seedBase64 = File.ReadAllText(keyFile).Trim();
            }
        }

        if (string.IsNullOrWhiteSpace(seedBase64))
        {
            throw new InvalidOperationException(
                "No miniEvidence Ed25519 key configured. Set MINIEVIDENCE_ED25519_PRIVATE_KEY " +
                "(base64 32-byte seed) or MINIEVIDENCE_KEY_FILE (path to a file holding it). " +
                "See src/MiniConcierge.Api/README.md for key generation. The API will not " +
                "start without an evidence signing key — an ephemeral key would break " +
                "signature verification across restarts. The evidence key MUST be distinct " +
                "from miniGovern's grant-signing key.");
        }

        var seed = Convert.FromBase64String(seedBase64);
        if (seed.Length != 32)
        {
            throw new InvalidOperationException(
                "MINIEVIDENCE_ED25519_PRIVATE_KEY must be base64 of a 32-byte Ed25519 seed.");
        }

        _privateKey = new Ed25519PrivateKeyParameters(seed, 0);
        _publicKey = _privateKey.GeneratePublicKey();
        var publicKeyBytes = _publicKey.GetEncoded();
        PublicKeyBase64 = Convert.ToBase64String(publicKeyBytes);
    }

    /// <summary>
    /// Signs a canonical body; returns the base64 signature. The body is
    /// the capsule digest — no timestamp is added, ever. The same digest
    /// always produces the same signature.
    /// </summary>
    public string Sign(string canonicalBody)
    {
        var bytes = Encoding.UTF8.GetBytes(canonicalBody);
        var signer = new Ed25519Signer();
        signer.Init(forSigning: true, _privateKey);
        signer.BlockUpdate(bytes, 0, bytes.Length);
        return Convert.ToBase64String(signer.GenerateSignature());
    }

    /// <summary>Verifies a base64 signature over a canonical body against this service's public key.</summary>
    public bool Verify(string canonicalBody, string signatureBase64) =>
        VerifyWithKey(canonicalBody, signatureBase64, PublicKeyBase64);

    /// <summary>
    /// Verifies a base64 signature over a canonical body against a given
    /// base64 public key. The verification path uses this with the
    /// capsule's STORED public key, so a capsule sealed under a retired
    /// key remains verifiable after rotation. A malformed key or
    /// signature verifies as false — never an exception.
    /// </summary>
    public bool VerifyWithKey(string canonicalBody, string signatureBase64, string publicKeyBase64)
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

        Ed25519PublicKeyParameters publicKey;
        try
        {
            var publicKeyBytes = Convert.FromBase64String(publicKeyBase64);
            if (publicKeyBytes.Length != 32)
            {
                return false;
            }

            publicKey = new Ed25519PublicKeyParameters(publicKeyBytes, 0);
        }
        catch (FormatException)
        {
            return false;
        }

        var bytes = Encoding.UTF8.GetBytes(canonicalBody);
        var signer = new Ed25519Signer();
        signer.Init(forSigning: false, publicKey);
        signer.BlockUpdate(bytes, 0, bytes.Length);
        return signer.VerifySignature(signature);
    }
}
