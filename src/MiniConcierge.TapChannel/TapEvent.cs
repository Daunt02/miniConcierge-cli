// TapEvent: every ingress enters as a record with full provenance.
// Discriminated shape: common provenance base + per-channel fields (D3).
// No anonymous taps — missing provenance is declined, never inferred.

namespace MiniConcierge.TapChannel;

/// <summary>
/// An ingress event on the tap channel. Common provenance every channel
/// must carry; channel-specific fields live on the concrete records.
/// </summary>
public abstract record TapEvent
{
    public required string EventId { get; init; }
    public required DateTimeOffset TimestampUtc { get; init; }

    public abstract IngressChannel Channel { get; }

    /// <summary>The single-use key: this exact presentation is consumable once.</summary>
    public abstract string SingleUseKey { get; }

    /// <summary>Byte-for-byte authoritative text: option label, transcript, approval body.</summary>
    public abstract string VerbatimText { get; }

    /// <summary>Who the tap is attributed to: user identity, worker id, sender, speaker.</summary>
    public abstract string Identity { get; }

    /// <summary>
    /// Names of provenance fields that are missing or empty.
    /// Empty means the event is admissible. Never inferred — checked, then declined.
    /// </summary>
    public virtual IEnumerable<string> MissingProvenance()
    {
        if (string.IsNullOrWhiteSpace(EventId))
        {
            yield return nameof(EventId);
        }

        if (TimestampUtc == default)
        {
            yield return nameof(TimestampUtc);
        }

        if (string.IsNullOrWhiteSpace(Identity))
        {
            yield return nameof(Identity);
        }

        if (string.IsNullOrWhiteSpace(VerbatimText))
        {
            yield return nameof(VerbatimText);
        }
    }
}

/// <summary>Chat widget tap: chat_id, widget_id, verbatim option label, timestamp, user identity.</summary>
public sealed record WidgetTapEvent : TapEvent
{
    public required string ChatId { get; init; }
    public required string WidgetId { get; init; }
    public required string VerbatimLabel { get; init; }
    public required string UserIdentity { get; init; }

    public override IngressChannel Channel => IngressChannel.WidgetTap;
    public override string SingleUseKey => $"widgettap:{WidgetId}";
    public override string VerbatimText => VerbatimLabel;
    public override string Identity => UserIdentity;

    public override IEnumerable<string> MissingProvenance()
    {
        foreach (var missing in base.MissingProvenance())
        {
            yield return missing;
        }

        if (string.IsNullOrWhiteSpace(ChatId))
        {
            yield return nameof(ChatId);
        }

        if (string.IsNullOrWhiteSpace(WidgetId))
        {
            yield return nameof(WidgetId);
        }
    }
}

/// <summary>Side-chat worker message: chat_id, worker/agent id, message id, timestamp.</summary>
public sealed record WorkerMessageEvent : TapEvent
{
    public required string ChatId { get; init; }
    public required string WorkerId { get; init; }
    public required string MessageId { get; init; }
    public required string VerbatimBody { get; init; }

    public override IngressChannel Channel => IngressChannel.WorkerMessage;
    public override string SingleUseKey => $"workermsg:{ChatId}:{MessageId}";
    public override string VerbatimText => VerbatimBody;
    public override string Identity => WorkerId;

    public override IEnumerable<string> MissingProvenance()
    {
        foreach (var missing in base.MissingProvenance())
        {
            yield return missing;
        }

        if (string.IsNullOrWhiteSpace(ChatId))
        {
            yield return nameof(ChatId);
        }

        if (string.IsNullOrWhiteSpace(WorkerId))
        {
            yield return nameof(WorkerId);
        }

        if (string.IsNullOrWhiteSpace(MessageId))
        {
            yield return nameof(MessageId);
        }
    }
}

/// <summary>Email approval: sender, subject/message id, timestamp.</summary>
public sealed record EmailApprovalEvent : TapEvent
{
    public required string Sender { get; init; }
    public required string MessageId { get; init; }
    public required string Subject { get; init; }
    public required string VerbatimBody { get; init; }

    public override IngressChannel Channel => IngressChannel.EmailApproval;
    public override string SingleUseKey => $"email:{Sender}:{MessageId}";
    public override string VerbatimText => VerbatimBody;
    public override string Identity => Sender;

    public override IEnumerable<string> MissingProvenance()
    {
        foreach (var missing in base.MissingProvenance())
        {
            yield return missing;
        }

        if (string.IsNullOrWhiteSpace(MessageId))
        {
            yield return nameof(MessageId);
        }

        if (string.IsNullOrWhiteSpace(Subject))
        {
            yield return nameof(Subject);
        }
    }
}

/// <summary>Voice approval: speaker identity, verbatim transcript, timestamp.</summary>
public sealed record VoiceApprovalEvent : TapEvent
{
    public required string SpeakerIdentity { get; init; }
    public required string ApprovalId { get; init; }
    public required string VerbatimTranscript { get; init; }

    public override IngressChannel Channel => IngressChannel.VoiceApproval;
    public override string SingleUseKey => $"voice:{SpeakerIdentity}:{ApprovalId}";
    public override string VerbatimText => VerbatimTranscript;
    public override string Identity => SpeakerIdentity;

    public override IEnumerable<string> MissingProvenance()
    {
        foreach (var missing in base.MissingProvenance())
        {
            yield return missing;
        }

        if (string.IsNullOrWhiteSpace(ApprovalId))
        {
            yield return nameof(ApprovalId);
        }
    }
}
