// File-backed claim store (D2): one record file per claim, named by claim id,
// mirroring the mission-dir record layout. Writes ONLY within its root
// directory — never to real mission dirs. LoadFromDirectory rebuilds the
// index from disk, so a second adapter instance sees the first's claims.

using System.Text.Json;
using System.Text.Json.Serialization;

namespace MiniConcierge.TapChannel;

/// <summary>
/// File-backed claim store. Each claim persists as one JSON file named
/// <c>{ClaimId}.json</c> under the store root. The root is the only place
/// this store ever writes.
/// </summary>
public sealed class FileTapClaimStore : ITapClaimStore
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        WriteIndented = true,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
    };

    private readonly string _rootDir;
    private readonly InMemoryTapClaimStore _index = new();

    public FileTapClaimStore(string rootDirectory)
    {
        if (string.IsNullOrWhiteSpace(rootDirectory))
        {
            throw new ArgumentException("A root directory is required.", nameof(rootDirectory));
        }

        _rootDir = Path.GetFullPath(rootDirectory);
        Directory.CreateDirectory(_rootDir);
    }

    public string RootDirectory => _rootDir;

    public bool TryAdd(TapClaim claim)
    {
        ArgumentNullException.ThrowIfNull(claim);

        if (!_index.TryAdd(claim))
        {
            return false;
        }

        WriteClaimFile(claim);
        return true;
    }

    public bool TryGet(string claimId, out TapClaim? claim) =>
        _index.TryGet(claimId, out claim);

    public bool TryGetBySingleUseKey(string singleUseKey, out TapClaim? claim) =>
        _index.TryGetBySingleUseKey(singleUseKey, out claim);

    public IReadOnlyList<TapClaim> GetAll() => _index.GetAll();

    /// <summary>Rebuilds a store from a directory of claim files.</summary>
    public static FileTapClaimStore LoadFromDirectory(string rootDirectory)
    {
        var store = new FileTapClaimStore(rootDirectory);

        foreach (var file in Directory.EnumerateFiles(store._rootDir, "*.json"))
        {
            var json = File.ReadAllText(file);
            var dto = JsonSerializer.Deserialize<ClaimFileDto>(json, JsonOptions);
            if (dto is null)
            {
                continue;
            }

            // Rebuild through the DTO; the file name must match the claim id.
            var claim = dto.ToClaim();
            if (!string.Equals(Path.GetFileNameWithoutExtension(file), claim.ClaimId, StringComparison.Ordinal))
            {
                throw new InvalidOperationException(
                    $"Claim file '{file}' names a different claim id ('{claim.ClaimId}').");
            }

            store._index.TryAdd(claim);
        }

        return store;
    }

    private void WriteClaimFile(TapClaim claim)
    {
        var fileName = SanitizeFileName(claim.ClaimId) + ".json";
        var path = Path.GetFullPath(Path.Combine(_rootDir, fileName));

        // Never write outside the root, even for a hostile claim id.
        if (!path.StartsWith(_rootDir + Path.DirectorySeparatorChar, StringComparison.Ordinal))
        {
            throw new InvalidOperationException(
                $"Refusing to write claim '{claim.ClaimId}' outside the store root.");
        }

        var dto = ClaimFileDto.FromClaim(claim);
        File.WriteAllText(path, JsonSerializer.Serialize(dto, JsonOptions));
    }

    private static string SanitizeFileName(string claimId)
    {
        var invalid = Path.GetInvalidFileNameChars();
        var chars = claimId.Select(c => invalid.Contains(c) || c == ':' ? '-' : c).ToArray();
        return new string(chars);
    }

    // Flat DTO: channel discriminator + the union of channel fields.
    private sealed record ClaimFileDto
    {
        public required string ClaimId { get; init; }
        public required string Channel { get; init; }
        public required string Disposition { get; init; }
        public required string EventId { get; init; }
        public required DateTimeOffset TimestampUtc { get; init; }
        public required string Verbatim { get; init; }
        public string? Interpretation { get; init; }
        public string? TransitionKind { get; init; }
        public string? TransitionSlice { get; init; }
        public string? DuplicateOfClaimId { get; init; }
        public string? DeclineRule { get; init; }
        public required string RecordReference { get; init; }
        public required DateTimeOffset ClaimedAtUtc { get; init; }
        public string? ChatId { get; init; }
        public string? WidgetId { get; init; }
        public string? UserIdentity { get; init; }
        public string? WorkerId { get; init; }
        public string? MessageId { get; init; }
        public string? Sender { get; init; }
        public string? Subject { get; init; }
        public string? SpeakerIdentity { get; init; }
        public string? ApprovalId { get; init; }

        public static ClaimFileDto FromClaim(TapClaim claim)
        {
            var dto = new ClaimFileDto
            {
                ClaimId = claim.ClaimId,
                Channel = claim.Event.Channel.ToString(),
                Disposition = claim.Disposition.ToString(),
                EventId = claim.Event.EventId,
                TimestampUtc = claim.Event.TimestampUtc,
                Verbatim = claim.Verbatim,
                Interpretation = claim.Interpretation,
                TransitionKind = claim.Transition?.Kind,
                TransitionSlice = claim.Transition?.SliceName,
                DuplicateOfClaimId = claim.DuplicateOfClaimId,
                DeclineRule = claim.DeclineRule,
                RecordReference = claim.RecordReference,
                ClaimedAtUtc = claim.ClaimedAtUtc,
            };

            return claim.Event switch
            {
                WidgetTapEvent w => dto with
                {
                    ChatId = w.ChatId, WidgetId = w.WidgetId, UserIdentity = w.UserIdentity,
                },
                WorkerMessageEvent m => dto with
                {
                    ChatId = m.ChatId, WorkerId = m.WorkerId, MessageId = m.MessageId,
                },
                EmailApprovalEvent e => dto with
                {
                    Sender = e.Sender, MessageId = e.MessageId, Subject = e.Subject,
                },
                VoiceApprovalEvent v => dto with
                {
                    SpeakerIdentity = v.SpeakerIdentity, ApprovalId = v.ApprovalId,
                },
                _ => throw new InvalidOperationException(
                    $"Unknown event type '{claim.Event.GetType().Name}'."),
            };
        }

        public TapClaim ToClaim()
        {
            TapEvent ev = Channel switch
            {
                nameof(IngressChannel.WidgetTap) => new WidgetTapEvent
                {
                    EventId = EventId,
                    TimestampUtc = TimestampUtc,
                    ChatId = ChatId ?? string.Empty,
                    WidgetId = WidgetId ?? string.Empty,
                    VerbatimLabel = Verbatim,
                    UserIdentity = UserIdentity ?? string.Empty,
                },
                nameof(IngressChannel.WorkerMessage) => new WorkerMessageEvent
                {
                    EventId = EventId,
                    TimestampUtc = TimestampUtc,
                    ChatId = ChatId ?? string.Empty,
                    WorkerId = WorkerId ?? string.Empty,
                    MessageId = MessageId ?? string.Empty,
                    VerbatimBody = Verbatim,
                },
                nameof(IngressChannel.EmailApproval) => new EmailApprovalEvent
                {
                    EventId = EventId,
                    TimestampUtc = TimestampUtc,
                    Sender = Sender ?? string.Empty,
                    MessageId = MessageId ?? string.Empty,
                    Subject = Subject ?? string.Empty,
                    VerbatimBody = Verbatim,
                },
                nameof(IngressChannel.VoiceApproval) => new VoiceApprovalEvent
                {
                    EventId = EventId,
                    TimestampUtc = TimestampUtc,
                    SpeakerIdentity = SpeakerIdentity ?? string.Empty,
                    ApprovalId = ApprovalId ?? string.Empty,
                    VerbatimTranscript = Verbatim,
                },
                _ => throw new InvalidOperationException($"Unknown channel '{Channel}'."),
            };

            return new TapClaim
            {
                ClaimId = ClaimId,
                Event = ev,
                Disposition = Enum.Parse<TapDisposition>(Disposition),
                Verbatim = Verbatim,
                Interpretation = Interpretation,
                Transition = TransitionKind is null
                    ? null
                    : new StateTransition { Kind = TransitionKind, SliceName = TransitionSlice },
                DuplicateOfClaimId = DuplicateOfClaimId,
                DeclineRule = DeclineRule,
                RecordReference = RecordReference,
                ClaimedAtUtc = ClaimedAtUtc,
            };
        }
    }
}
