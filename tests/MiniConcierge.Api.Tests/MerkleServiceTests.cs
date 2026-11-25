using MiniConcierge.Api.Services;
using Xunit;

namespace MiniConcierge.Api.Tests;

/// <summary>
/// R6-AC7: Merkle digests byte-identical to the TypeScript reference.
/// Vectors generated from the REAL crypto.ts via bun (the O-2 lesson —
/// vectors from the actual file, never from a re-implementation):
/// <code>
/// bun /tmp/r6-oracle.mjs   # imports computeMerkleRoot + sha256 from
///   missions/MINICONCIERGE-V03-FULL-REMEDIATION-001/repo/src/kernel/crypto.ts
///   (sha256 7178a12d8d7c7a94701d203014a32680ee16171965c55726)
/// </code>
/// Leaves are sha256("leaf-alpha" | "leaf-beta" | "leaf-gamma" |
/// "leaf-delta"). The C# service sorts leaves before the pairwise pass
/// (the TS caller c4-sealing.ts sorts; the TS helper itself does not) —
/// feeding unsorted leaves must yield the root over the SORTED leaves.
/// </summary>
public sealed class MerkleServiceTests
{
    // sha256("leaf-alpha") etc., via the real crypto.ts.
    private const string LeafA = "da1debdc9e4426cc4f7f0ab1d52d8b550875e5ada9cac769def65fdba6c66fa4";
    private const string LeafB = "00ff1ed6ef7a3c4ee70017fd92da3bf4696252ffe752ad299e817ac46e63ed1b";
    private const string LeafC = "955d2bad801cfdd18b47efb04203eb0da4ca4633fa773512525dc03f162322cd";
    private const string LeafD = "4159d8cc298f41625d4fb0b93aecb9f53e25de5915d942904c3a2bd4eecaf145";

    [Fact]
    public void EmptyTree_IsSha256OfSentinel()
    {
        Assert.Equal(
            "0279d5004657a1e815912f9ccb964102391a66c302764b8cb29448f126aa6b34",
            MerkleService.ComputeMerkleRoot([]));
    }

    [Fact]
    public void SingleLeaf_ReturnsItself()
    {
        Assert.Equal(LeafA, MerkleService.ComputeMerkleRoot([LeafA]));
    }

    [Fact]
    public void Pair_IsSha256OfConcatenation()
    {
        Assert.Equal(
            "a268208bf7f5391c882ea030d28febc2a57b2e8bfed2f6a5d6d548aed32c4372",
            MerkleService.ComputeMerkleRoot([LeafA, LeafB]));
    }

    [Fact]
    public void Triple_DuplicatesOddLeaf()
    {
        Assert.Equal(
            "411179fb04f804e835f24bdf6ff8ea315323d932ba6f52109724deecfadc480d",
            MerkleService.ComputeMerkleRoot([LeafA, LeafB, LeafC]));
    }

    [Fact]
    public void Quad_MatchesOracle()
    {
        Assert.Equal(
            "c52dc5e3b8ab3763b967ccdfa5a84a6723dcb54ca307e9d0a36eff141d2a13fe",
            MerkleService.ComputeMerkleRoot([LeafA, LeafB, LeafC, LeafD]));
    }

    [Fact]
    public void UnsortedInput_YieldsRootOverSortedLeaves()
    {
        // The TS helper alone gives a DIFFERENT root for unsorted input
        // (acd168bd…); the C# service sorts first, so it must yield the
        // sorted root (107bae5f…).
        Assert.Equal(
            "107bae5f26fbc7e0d73634d70f2b390216599aa715f4225dd39d44d8424f3d62",
            MerkleService.ComputeMerkleRoot([LeafD, LeafB, LeafA, LeafC]));
    }
}
