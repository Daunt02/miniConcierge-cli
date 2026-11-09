using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace MiniConcierge.Api.Services;

/// <summary>
/// Canonical JSON + SHA-256 digest helper (R4 §"Canonical JSON + digest
/// compatibility"). Produces byte-identical digests to the TypeScript
/// reference (crypto.ts:33 — sort keys, no whitespace):
/// object keys sorted (ordinal), no whitespace, arrays in order, standard
/// JSON string escaping with non-ASCII characters emitted raw (as
/// JSON.stringify does — NOT \u-escaped).
/// A digest mismatch is a falsifiable defect, not a formatting preference.
/// Contract tests verify this against vectors generated from an independent
/// implementation of the same rule (Python json.dumps with sort_keys=True,
/// separators=(',', ':'), ensure_ascii=False); the v03 repo's crypto.ts was
/// not locatable in this workspace, which is recorded in the receipt.
///
/// Implementation note: the string escaper is hand-written (escape only
/// '"' , '\' and control characters U+0000–U+001F; emit everything else —
/// including astral-plane characters such as emoji — raw UTF-8). The
/// stock <see cref="System.Text.Encodings.Web.JavaScriptEncoder"/>
/// (including UnsafeRelaxedJsonEscaping, whose allowed ranges cover the BMP
/// only) escapes astral characters as \uD83D\uDD11 surrogate pairs, which
/// diverges from JSON.stringify. The oracle vector for "🔑" caught this
/// (2026-11-08 diagnostic run); the hand-written escaper is the fix.
/// </summary>
public static class CanonicalJson
{
    /// <summary>Canonicalizes an arbitrary value (object graph, JsonElement, ...).</summary>
    public static string Stringify(object? value)
    {
        using var document = JsonSerializer.SerializeToDocument(value);
        return Stringify(document.RootElement);
    }

    /// <summary>Canonicalizes a <see cref="JsonElement"/>.</summary>
    public static string Stringify(JsonElement element)
    {
        var builder = new StringBuilder();
        WriteCanonical(builder, element);
        return builder.ToString();
    }

    /// <summary>SHA-256 hex (lowercase) of the UTF-8 bytes of <paramref name="text"/>.</summary>
    public static string Sha256Hex(string text) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text))).ToLowerInvariant();

    /// <summary>
    /// Formats a UTC timestamp for canonical payloads: ISO 8601 with
    /// microsecond precision and a 'Z' suffix (matching the timestamptz
    /// precision the database stores). All canonical timestamps use this
    /// form so the signed body is deterministic.
    /// </summary>
    public static string FormatTimestamp(DateTime value) =>
        value.ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss.ffffffZ", CultureInfo.InvariantCulture);

    private static void WriteCanonical(StringBuilder builder, JsonElement element)
    {
        switch (element.ValueKind)
        {
            case JsonValueKind.Object:
                builder.Append('{');
                var first = true;
                foreach (var property in element.EnumerateObject()
                    .OrderBy(p => p.Name, StringComparer.Ordinal))
                {
                    if (!first)
                        builder.Append(',');
                    first = false;
                    AppendQuoted(builder, property.Name);
                    builder.Append(':');
                    WriteCanonical(builder, property.Value);
                }

                builder.Append('}');
                break;
            case JsonValueKind.Array:
                builder.Append('[');
                first = true;
                foreach (var item in element.EnumerateArray())
                {
                    if (!first)
                        builder.Append(',');
                    first = false;
                    WriteCanonical(builder, item);
                }

                builder.Append(']');
                break;
            case JsonValueKind.String:
                AppendQuoted(builder, element.GetString()!);
                break;
            case JsonValueKind.Number:
                // Preserve the literal exactly (no float reformatting).
                builder.Append(element.GetRawText());
                break;
            case JsonValueKind.True:
                builder.Append("true");
                break;
            case JsonValueKind.False:
                builder.Append("false");
                break;
            case JsonValueKind.Null:
            case JsonValueKind.Undefined:
                builder.Append("null");
                break;
            default:
                throw new InvalidOperationException($"Unsupported JSON kind: {element.ValueKind}");
        }
    }

    /// <summary>
    /// Appends a JSON string literal. Escapes only '"' , '\' and control
    /// characters U+0000–U+001F (JSON.stringify rules); every other character
    /// — including non-ASCII and astral-plane characters — is emitted raw.
    /// Control-character escapes use the short forms (\b \f \n \r \t) where
    /// JSON.stringify uses them, else lowercase \u00XX.
    /// </summary>
    private static void AppendQuoted(StringBuilder builder, string value)
    {
        builder.Append('"');
        foreach (var ch in value)
        {
            switch (ch)
            {
                case '"':
                    builder.Append("\\\"");
                    break;
                case '\\':
                    builder.Append("\\\\");
                    break;
                case '\b':
                    builder.Append("\\b");
                    break;
                case '\f':
                    builder.Append("\\f");
                    break;
                case '\n':
                    builder.Append("\\n");
                    break;
                case '\r':
                    builder.Append("\\r");
                    break;
                case '\t':
                    builder.Append("\\t");
                    break;
                default:
                    if (ch < 0x20)
                        builder.Append("\\u").Append(((int)ch).ToString("x4", CultureInfo.InvariantCulture));
                    else
                        builder.Append(ch);
                    break;
            }
        }

        builder.Append('"');
    }
}
