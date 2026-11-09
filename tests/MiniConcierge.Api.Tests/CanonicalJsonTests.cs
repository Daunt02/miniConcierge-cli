using System.Text.Json;
using MiniConcierge.Api.Services;
using Xunit;

namespace MiniConcierge.Api.Tests;

/// <summary>
/// Canonical-JSON contract tests (R4-AC11). Vectors generated from an
/// independent implementation of the same rule (Python json.dumps with
/// sort_keys=True, separators=(',', ':'), ensure_ascii=False) — the v03
/// repo's crypto.ts was not locatable in this workspace, which is recorded
/// in the R4 receipt. The rule: object keys sorted (ordinal), no whitespace,
/// arrays in order, non-ASCII emitted raw.
/// </summary>
public sealed class CanonicalJsonTests
{
    [Theory]
    [InlineData(
        """{"b": 1, "a": 2}""",
        """{"a":2,"b":1}""",
        "d3626ac30a87e6f7a6428233b3c68299976865fa5508e4267c5415c76af7a772")]
    [InlineData(
        """{"z": {"d": 4, "c": 3}, "a": [3, 2, {"y": 1, "x": 0}]}""",
        """{"a":[3,2,{"x":0,"y":1}],"z":{"c":3,"d":4}}""",
        "f4bc6c16996659f05cc3f96745bb708e0dcb071bf80806809ebb76db2b25ec0e")]
    [InlineData(
        """{"name": "café ☃", "emoji": "🔑"}""",
        """{"emoji":"🔑","name":"café ☃"}""",
        "94fa24872b18cabe54cf7086d8ee867d314531dd0236480c3a8562338b16698d")]
    [InlineData(
        "{\"q\": \"a\\\"b\\\\c\\nd\\te\\u0001f\"}",
        "{\"q\":\"a\\\"b\\\\c\\nd\\te\\u0001f\"}",
        "cb77412149bd3c078e93179ebe49e478bfa51168256b342380f47cbaae91ede5")]
    [InlineData(
        """{"f": 1.5, "i": -3, "big": 123456789012345, "zero": 0}""",
        """{"big":123456789012345,"f":1.5,"i":-3,"zero":0}""",
        "0e1130aa2e99b8967d7bba0f12a008d91bd15af0883d917951735896da747957")]
    [InlineData(
        """{"n": null, "t": true, "f": false}""",
        """{"f":false,"n":null,"t":true}""",
        "22e00dc2f7b01420f940fbdbfbdf34fa0667cc6500186495023ba37722cbd05e")]
    [InlineData("{}", "{}", "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a")]
    [InlineData("[]", "[]", "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945")]
    [InlineData(
        """[1, "two", {"b": 1, "a": 2}, null, true]""",
        """[1,"two",{"a":2,"b":1},null,true]""",
        "af6cfaceeb6ced2eb3e593d3685deafe6deaa5cf640d7745d854dcbd9880f25d")]
    [InlineData(
        """{"capabilities": ["mission.approve", "mission.execute"], "expiresAt": "2026-11-09T22:00:00Z", "grantedTo": "11111111-1111-1111-1111-111111111111", "id": "22222222-2222-2222-2222-222222222222", "issuedAt": "2026-11-08T22:00:00Z", "issuer": "miniGovern", "keyId": "ed25519-0123456789abcdef", "missionId": "33333333-3333-3333-3333-333333333333", "permittedSideEffect": "WRITE", "policyId": "sec-baseline-c0c4-ratified", "policyVersion": 1, "requestId": "44444444-4444-4444-4444-444444444444", "specHash": "aabbcc", "specVersion": "v1", "targetResources": ["mission:33333333-3333-3333-3333-333333333333"]}""",
        """{"capabilities":["mission.approve","mission.execute"],"expiresAt":"2026-11-09T22:00:00Z","grantedTo":"11111111-1111-1111-1111-111111111111","id":"22222222-2222-2222-2222-222222222222","issuedAt":"2026-11-08T22:00:00Z","issuer":"miniGovern","keyId":"ed25519-0123456789abcdef","missionId":"33333333-3333-3333-3333-333333333333","permittedSideEffect":"WRITE","policyId":"sec-baseline-c0c4-ratified","policyVersion":1,"requestId":"44444444-4444-4444-4444-444444444444","specHash":"aabbcc","specVersion":"v1","targetResources":["mission:33333333-3333-3333-3333-333333333333"]}""",
        "15253a482b9f8dd5ef99cfe4e127bb3559e6fee7a8b4307a9dca45613410e58e")]
    public void Stringify_MatchesOracleVector(string inputJson, string expectedCanonical, string expectedSha256)
    {
        using var document = JsonDocument.Parse(inputJson);
        var canonical = CanonicalJson.Stringify(document.RootElement);
        Assert.Equal(expectedCanonical, canonical);
        Assert.Equal(expectedSha256, CanonicalJson.Sha256Hex(canonical));
    }

    [Fact]
    public void Stringify_ObjectGraph_SortsKeysRecursively()
    {
        var canonical = CanonicalJson.Stringify(new Dictionary<string, object?>
        {
            ["z"] = new Dictionary<string, object?> { ["b"] = 2, ["a"] = 1 },
            ["a"] = new List<object?> { 3, "x" },
        });
        Assert.Equal("""{"a":[3,"x"],"z":{"a":1,"b":2}}""", canonical);
    }

    [Fact]
    public void Sha256Hex_KnownValue()
    {
        Assert.Equal(
            "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
            CanonicalJson.Sha256Hex("test"));
    }

    [Fact]
    public void FormatTimestamp_MicrosecondUtcForm()
    {
        var value = new DateTime(2026, 11, 8, 22, 0, 0, DateTimeKind.Utc).AddTicks(1234560);
        Assert.Equal("2026-11-08T22:00:00.123456Z", CanonicalJson.FormatTimestamp(value));
    }
}
