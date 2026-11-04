// The tap channel's ingress types (D3: all ingress — workers, email, voice).
// Reference model: these describe ingress events, never contact live runtimes.

namespace MiniConcierge.TapChannel;

/// <summary>The four ingress channels the tap-channel adapter covers.</summary>
public enum IngressChannel
{
    WidgetTap,
    WorkerMessage,
    EmailApproval,
    VoiceApproval,
}

/// <summary>Disposition of a tap once the adapter has processed it.</summary>
public enum TapDisposition
{
    /// <summary>Recorded. Carries a state transition only when the tap was an
    /// explicitly-designated authorization selector.</summary>
    Consumed,

    /// <summary>A repeat presentation of an already-consumed single-use key.
    /// Zero state change; the answer cites the existing claim.</summary>
    Duplicate,

    /// <summary>Refused: missing/forged provenance, or a verbatim label that
    /// does not match its designated selector. Recorded with the rule cited.</summary>
    Declined,
}
