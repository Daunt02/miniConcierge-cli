namespace MiniConcierge.Api.Services;

/// <summary>
/// R6 Merkle root — byte-identical to the TypeScript reference
/// (<c>crypto.ts</c> <c>computeMerkleRoot</c> :51, with the caller's sort
/// from <c>c4-sealing.ts</c> applied here: leaves are sorted (ordinal)
/// before the pairwise pass). Pairwise SHA-256 over the concatenated hex
/// strings, odd-leaf duplication, empty-tree case
/// <c>sha256('EMPTY_MERKLE_TREE')</c>, single leaf returns itself.
/// SHA-256 over bytes via <see cref="System.Security.Cryptography"/>.
/// Contract tests verify this against vectors generated from the real
/// crypto.ts via bun (see MerkleServiceTests — the O-2 lesson: vectors
/// from the actual file, never from a re-implementation).
/// </summary>
public static class MerkleService
{
    /// <summary>Computes the Merkle root over leaf digests (hex strings). Sorts the leaves first.</summary>
    public static string ComputeMerkleRoot(IEnumerable<string> leafHashes)
    {
        var current = leafHashes.OrderBy(h => h, StringComparer.Ordinal).ToList();
        if (current.Count == 0)
        {
            return CanonicalJson.Sha256Hex("EMPTY_MERKLE_TREE");
        }

        if (current.Count == 1)
        {
            return current[0];
        }

        while (current.Count > 1)
        {
            var next = new List<string>(current.Count / 2 + 1);
            for (var i = 0; i < current.Count; i += 2)
            {
                // Odd leaf count: duplicate the last element (TS rule).
                var right = i + 1 < current.Count ? current[i + 1] : current[i];
                next.Add(CanonicalJson.Sha256Hex(current[i] + right));
            }

            current = next;
        }

        return current[0];
    }
}
