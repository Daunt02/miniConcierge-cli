// Idempotency contract — §17 of adapter-architecture-PROPOSAL-2026-10-08.
// Every effectful invocation carries mission/slice/authorization/invocation
// identity plus an idempotency key, so a retry resolves to "already accepted"
// instead of performing the side effect twice (critical when miniCube restarts).

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// Idempotency key. Canonical form: "mission/mission-slice/authorization",
/// e.g. "m-123/s-007/a-991" (see <see cref="For"/>).
/// </summary>
public sealed record IdempotencyKey(string Value)
{
    /// <summary>
    /// Builds the canonical key from the invocation envelope identities.
    /// Pure function on contract data.
    /// </summary>
    public static IdempotencyKey For(
        MissionId missionId,
        MissionSliceId sliceId,
        AuthorizationId authorizationId)
        => new($"{missionId.Value}/{sliceId.Value}/{authorizationId.Value}");
}

/// <summary>
/// The invocation envelope every effectful call carries (§17).
/// </summary>
public sealed record InvocationEnvelope(
    MissionId MissionId,
    MissionSliceId SliceId,
    AuthorizationId AuthorizationId,
    InvocationId InvocationId,
    IdempotencyKey IdempotencyKey);
