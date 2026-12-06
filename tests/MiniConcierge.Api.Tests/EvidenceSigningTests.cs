using Microsoft.Extensions.Configuration;
using MiniConcierge.Api.Services;
using Xunit;

namespace MiniConcierge.Api.Tests;

/// <summary>
/// R6 evidence-signing tests: real BouncyCastle Ed25519, the DISTINCT
/// evidence key (never the grant-signing key). The test key is a fixed
/// seed (random 32 bytes, generated once for this file) so results are
/// deterministic. The seed is a TEST key only — it never leaves the test
/// project. Distinctness is proven by keyId AND by public key: the
/// evidence service's keyId is "minievidence-ed25519-primary" and its
/// public key differs from the grant service's.
/// </summary>
public sealed class EvidenceSigningTests
{
    public const string TestSeedBase64 = "wQ62u0tZg1AQWUERbORcKMr0leiEjnAjGzEmj25/0CU=";

    private static EvidenceSigningService SigningWithTestKey()
    {
        Environment.SetEnvironmentVariable("MINIEVIDENCE_ED25519_PRIVATE_KEY", TestSeedBase64);
        Environment.SetEnvironmentVariable("MINIEVIDENCE_KEY_FILE", null);
        var configuration = new ConfigurationBuilder()
            .AddInMemoryCollection(new Dictionary<string, string?>
            {
                ["Evidence:KeyId"] = "minievidence-ed25519-primary",
            })
            .Build();
        return new EvidenceSigningService(configuration);
    }

    [Fact]
    public void KeyId_IsDistinctFromGrantKey()
    {
        var signing = SigningWithTestKey();
        Assert.Equal("minievidence-ed25519-primary", signing.KeyId);
        Assert.NotEqual(GrantSigningTests.TestSeedBase64, TestSeedBase64);
    }

    [Fact]
    public void Sign_Then_Verify_RoundTrips()
    {
        var signing = SigningWithTestKey();
        var digest = "da1debdc9e4426cc4f7f0ab1d52d8b550875e5ada9cac769def65fdba6c66fa4";
        var signature = signing.Sign(digest);
        Assert.Equal(88, signature.Length); // base64 of 64 bytes
        Assert.True(signing.Verify(digest, signature));
    }

    [Fact]
    public void SameDigest_SignedTwice_YieldsSameSignature()
    {
        // R6-AC4: no timestamp in the signature input — Ed25519 is
        // deterministic, so the same digest always produces the same
        // signature, and both verify.
        var signing = SigningWithTestKey();
        var digest = "da1debdc9e4426cc4f7f0ab1d52d8b550875e5ada9cac769def65fdba6c66fa4";
        var first = signing.Sign(digest);
        var second = signing.Sign(digest);
        Assert.Equal(first, second);
        Assert.True(signing.Verify(digest, first));
        Assert.True(signing.Verify(digest, second));
    }

    [Fact]
    public void Verify_ForgedSignature_Fails()
    {
        var signing = SigningWithTestKey();
        var digest = "da1debdc9e4426cc4f7f0ab1d52d8b550875e5ada9cac769def65fdba6c66fa4";
        var signature = signing.Sign(digest);
        var forged = signature[..10] + (signature[10] == 'A' ? 'B' : 'A') + signature[11..];
        Assert.False(signing.Verify(digest, forged));
    }

    [Fact]
    public void Verify_WrongDigest_Fails()
    {
        var signing = SigningWithTestKey();
        var signature = signing.Sign("da1debdc9e4426cc4f7f0ab1d52d8b550875e5ada9cac769def65fdba6c66fa4");
        Assert.False(signing.Verify("00ff1ed6ef7a3c4ee70017fd92da3bf4696252ffe752ad299e817ac46e63ed1b", signature));
    }

    [Fact]
    public void VerifyWithKey_StoredPublicKey_RoundTrips_AndOtherKey_Fails()
    {
        // The verification path verifies against the capsule's STORED
        // public key (rotation safety): the stored key verifies, any
        // other key does not.
        var signing = SigningWithTestKey();
        var digest = "da1debdc9e4426cc4f7f0ab1d52d8b550875e5ada9cac769def65fdba6c66fa4";
        var signature = signing.Sign(digest);
        Assert.True(signing.VerifyWithKey(digest, signature, signing.PublicKeyBase64));

        Environment.SetEnvironmentVariable("MINIGOVERN_ED25519_PRIVATE_KEY", GrantSigningTests.TestSeedBase64);
        var grantSigning = new GrantSigningService();
        Assert.False(signing.VerifyWithKey(digest, signature, grantSigning.PublicKeyBase64));
    }
}
