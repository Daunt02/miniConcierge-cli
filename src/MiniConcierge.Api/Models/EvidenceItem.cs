namespace MiniConcierge.Api.Models;

/// <summary>
/// R6 Merkle leaf record: one leaf of a capsule's evidence Merkle tree.
/// Leaves are materialized at seal time from stored rows (the run's
/// receipts, the mission, the grant, the run's gate decisions) and bound
/// to the capsule in the same transaction as the seal.
/// <para>
/// Leaf classes (see CapsuleService.BuildLeaves):
/// <list type="bullet">
/// <item>Recomputable leaves (INTAKE_RECEIPT, DAG_SPEC, GATE_DECISIONS):
/// recomputed from stored rows at verify time — tampering a stored row
/// changes the recomputed digest and fails verification.</item>
/// <item>Digest-anchored leaves (EXECUTION_LOG, OUTPUT_ARTIFACT): R5
/// stores step log digests and artifact digests, not the log text or
/// artifact bytes — the bytes the API received at step-report time are
/// not persisted. The leaf IS the stored digest, and verification
/// re-reads the stored digest from the RunStep row. A general content
/// store that makes leaf bytes re-readable is R3's remaining work
/// (general evidence store), not this slice — recorded in the R6 receipt,
/// not hidden.</item>
/// </list>
/// A digest without bytes (or a stored row) behind it is an error, not a
/// record — the seal refuses a capsule whose leaves cannot be re-read.
/// </para>
/// </summary>
public sealed class EvidenceItem
{
    public Guid Id { get; set; }

    /// <summary>
    /// The capsule this leaf belongs to (FK to Capsule.Id). Nullable
    /// until sealed — this slice materializes leaves bound at seal time,
    /// so no unbound rows are created here; the column stays nullable
    /// for the "recorded as the run completes, bound at seal time" shape.
    /// </summary>
    public Guid? CapsuleId { get; set; }

    public Guid RunId { get; set; }

    /// <summary>Position in the SORTED leaf order used for the Merkle root computation.</summary>
    public int LeafIndex { get; set; }

    /// <summary>INTAKE_RECEIPT | DAG_SPEC | EXECUTION_LOG | GATE_DECISIONS | OUTPUT_ARTIFACT.</summary>
    public required string Kind { get; set; }

    /// <summary>SHA-256 hex (the leaf digest).</summary>
    public required string Digest { get; set; }

    /// <summary>
    /// Where the bytes live — the digest IS the content address (REV1
    /// §5.3). For digest-anchored leaves this is the stored digest
    /// itself; for recomputable leaves it names the stored record the
    /// digest was recomputed from (see <see cref="SourceRef"/>).
    /// </summary>
    public required string ContentAddress { get; set; }

    /// <summary>
    /// How to re-read the leaf's source at verify time: the step index
    /// for EXECUTION_LOG, "stepIndex:artifactName" for OUTPUT_ARTIFACT,
    /// null for the run-level leaves (recomputed from the mission /
    /// grant / run rows).
    /// </summary>
    public string? SourceRef { get; set; }

    public DateTime CreatedAtUtc { get; set; }
}
