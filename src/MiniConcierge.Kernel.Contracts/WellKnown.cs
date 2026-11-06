// Well-known identifiers for the execution port.
// D3 (ruled 2026-11-01): the vertical's protocol translation targets the live
// miniCube protocol. These identifiers name the binding; slice (i) resolves
// them to concrete protocol entry points. Naming only — no contact.

namespace MiniConcierge.Kernel.Contracts;

/// <summary>
/// Well-known contract and protocol identifiers for the execution port.
/// </summary>
public static class WellKnown
{
    /// <summary>The kernel execution-port contract (contract-id@version form).</summary>
    public static readonly ContractId ExecutionPortContract =
        new("kernel.execution-port@v1");

    /// <summary>
    /// The live miniCube protocol target (D3 ruled). Slice (i) binds the
    /// translation to the cubed supervisor's submission path under this id.
    /// </summary>
    public static readonly ProtocolId MiniCubeProtocol =
        new("minicube.protocol/v1");

    /// <summary>The execution capability carried by authorized requests.</summary>
    public static readonly CapabilityId ExecuteCapability =
        new("minicube.execute");
}
