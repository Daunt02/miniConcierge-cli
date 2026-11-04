// Fixture builders: every ingress event in the suite is a fixture.
// The reference model never contacts the live widget/tap runtime.

namespace MiniConcierge.TapChannel.Tests;

internal static class TestFixtures
{
    private static readonly DateTimeOffset FixedTime =
        new(2026, 11, 4, 15, 30, 0, TimeSpan.Zero);

    public static WidgetTapEvent WidgetTap(
        string widgetId = "widget-015150e8-302c-4333-a96d-f38779e4b07c",
        string label = "Authorize slice (ii) execution",
        string chatId = "b34c3118-e21f-4a39-9876-790fe78e6ab0",
        string user = "benjamin") =>
        new()
        {
            EventId = widgetId,
            TimestampUtc = FixedTime,
            ChatId = chatId,
            WidgetId = widgetId,
            VerbatimLabel = label,
            UserIdentity = user,
        };

    public static WorkerMessageEvent WorkerMessage(
        string messageId = "msg-9840d76e",
        string body = "Slice (ii) executed. Report filed.",
        string workerId = "9840d76e-83d6-4f0f-8c9e-2fc4b582213e") =>
        new()
        {
            EventId = messageId,
            TimestampUtc = FixedTime,
            ChatId = "b34c3118-e21f-4a39-9876-790fe78e6ab0",
            WorkerId = workerId,
            MessageId = messageId,
            VerbatimBody = body,
        };

    public static EmailApprovalEvent EmailApproval(
        string messageId = "email-001",
        string body = "Approved: proceed with the merge.",
        string sender = "benjamin@example.com") =>
        new()
        {
            EventId = messageId,
            TimestampUtc = FixedTime,
            Sender = sender,
            MessageId = messageId,
            Subject = "Re: merge approval",
            VerbatimBody = body,
        };

    public static VoiceApprovalEvent VoiceApproval(
        string approvalId = "voice-001",
        string transcript = "Yes, authorize the slice.",
        string speaker = "benjamin") =>
        new()
        {
            EventId = approvalId,
            TimestampUtc = FixedTime,
            SpeakerIdentity = speaker,
            ApprovalId = approvalId,
            VerbatimTranscript = transcript,
        };

    public static DesignatedSelector DesignatedSliceIiAuth(
        string widgetId = "widget-015150e8-302c-4333-a96d-f38779e4b07c",
        string label = "Authorize slice (ii) execution") =>
        new()
        {
            SelectorKey = $"widgettap:{widgetId}",
            DesignatedLabel = label,
            SliceName = "slice (ii)",
            Bounds = "C# reference implementation, new branch tapchannel-ingress/slice-ii, fixtures only",
        };

    public static TapChannelIngressAdapter Adapter(
        ITapClaimStore? store = null,
        IReadOnlyList<DesignatedSelector>? designated = null) =>
        new(store ?? new InMemoryTapClaimStore(), designated ?? []);
}
