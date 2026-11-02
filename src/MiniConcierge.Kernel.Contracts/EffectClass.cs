// Effect classification — §16 of adapter-architecture-PROPOSAL-2026-10-08.
// Declared by adapters in their manifest; feeds policy evaluation.
// It does not grant permission.

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// The effect class of a capability. Declared, never inferred.
/// </summary>
public enum EffectClass
{
    Pure,
    ReadOnly,
    IdempotentWrite,
    NonIdempotentWrite,
    Destructive
}
