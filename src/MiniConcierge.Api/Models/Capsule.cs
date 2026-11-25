namespace MiniConcierge.Api.Models;

/// <summary>
/// R6 sealed evidence record (capsule): the durable capsule a run's
/// receipts are sealed into. The capsule is the sealed evidence record:
/// <c>EvidenceMerkleRoot</c> over the run's receipt leaves,
/// <c>CapsuleDigest</c> (SHA-256 over the canonical capsule payload),
/// <c>Signature</c> (real Ed25519 over the capsule digest — no timestamp
/// in the signature input), and <c>KeyId</c> (the evidence key that signed
/// it, distinct from miniGovern's grant-signing key).
/// <c>VerificationStatus</c> is derived from the latest verification
/// record, never asserted at seal time (UNVERIFIED until the verification
/// path runs). The evidence public key is stored on the capsule at seal
/// time, so a capsule stays verifiable under its own key after a key
/// rotation (rotation freezes the old keyId for NEW seals; old capsules
/// still verify — see the R6 receipt).
/// </summary>
public sealed class Capsule
{
    public Guid Id { get; set; }

    /// <summary>
    /// Server-issued, TS shape: <c>capsule_&lt;missionId&gt;_&lt;capsuleDigest-prefix-12&gt;</c>.
    /// Unique: the same inputs reproduce the same capsule id, so a re-seal
    /// with unchanged evidence returns the existing capsule instead of
    /// duplicating it.
    /// </summary>
    public required string CapsuleId { get; set; }

    public Guid MissionId { get; set; }

    public Guid RunId { get; set; }

    /// <summary>Merkle root over the run's receipt leaves (sorted, pairwise SHA-256).</summary>
    public required string EvidenceMerkleRoot { get; set; }

    /// <summary>SHA-256 over the canonical capsule payload (portalConfigHash:policyHash:intakePlanHash:merkleRoot).</summary>
    public required string CapsuleDigest { get; set; }

    /// <summary>Real Ed25519 signature (base64, 64 bytes) over the capsule digest. No timestamp in the input.</summary>
    public required string Signature { get; set; }

    /// <summary>The evidence key that signed it (e.g. minievidence-ed25519-primary).</summary>
    public required string KeyId { get; set; }

    /// <summary>
    /// Base64 evidence public key stored at seal time. The verification
    /// path verifies against THIS key (not the currently configured key),
    /// so capsules sealed under a retired key remain verifiable.
    /// </summary>
    public required string EvidencePublicKeyBase64 { get; set; }

    public DateTime SealedAtUtc { get; set; }

    /// <summary>Service identity, never a client-supplied string.</summary>
    public required string SealedBy { get; set; }

    /// <summary>UNVERIFIED | VERIFIED | FAILED — derived from the latest verification record.</summary>
    public required string VerificationStatus { get; set; }
}

/// <summary>GET /api/v2/capsules/{id} response body (capsule + latest verification summary).</summary>
public sealed record CapsuleResponse(
    Guid Id,
    string CapsuleId,
    Guid MissionId,
    Guid RunId,
    string EvidenceMerkleRoot,
    string CapsuleDigest,
    string Signature,
    string KeyId,
    string EvidencePublicKeyBase64,
    DateTime SealedAtUtc,
    string SealedBy,
    string VerificationStatus,
    VerificationSummary? LatestVerification)
{
    public static CapsuleResponse From(Capsule capsule, VerificationRecord? latest) => new(
        capsule.Id,
        capsule.CapsuleId,
        capsule.MissionId,
        capsule.RunId,
        capsule.EvidenceMerkleRoot,
        capsule.CapsuleDigest,
        capsule.Signature,
        capsule.KeyId,
        capsule.EvidencePublicKeyBase64,
        capsule.SealedAtUtc,
        capsule.SealedBy,
        capsule.VerificationStatus,
        latest is null ? null : VerificationSummary.From(latest));
}

/// <summary>One verification attempt summarized on a capsule read.</summary>
public sealed record VerificationSummary(
    Guid VerificationId,
    string Result,
    string RecomputedMerkleRoot,
    bool SignatureValid,
    bool ReplayMatches,
    DateTime VerifiedAtUtc)
{
    public static VerificationSummary From(VerificationRecord record) => new(
        record.Id,
        record.Result,
        record.RecomputedMerkleRoot,
        record.SignatureValid,
        record.ReplayMatches,
        record.VerifiedAtUtc);
}
