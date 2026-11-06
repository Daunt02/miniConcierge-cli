// Capability grant — §22 of adapter-architecture-PROPOSAL-2026-10-08.
// The adapter receives a grant, not a policy object. The grant is
// scope-narrowing only (§23): the adapter cannot expand it, e.g. it cannot
// transform "repo:A/B" into "all GitHub repositories". This is where the
// standing "no inferred capability" rule becomes structural.

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// A bounded grant of capability handed to an adapter for one execution.
/// Narrowing only; expansion is not representable.
/// </summary>
public sealed record CapabilityGrant(
    CapabilityId Capability,
    string Resource,
    string Operation,
    string? Network,
    long MaxBytes,
    TimeSpan Deadline,
    string CredentialRef);
