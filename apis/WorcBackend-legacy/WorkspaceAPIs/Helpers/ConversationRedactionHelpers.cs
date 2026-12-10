namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Keeps transcript rows that the model has not redacted out of every read.
/// </summary>
public static class ConversationRedactionHelpers
{
    private const string PendingJson = "{\"redaction\":{\"status\":\"pending\"}}";
    private const string FailedJson = "{\"redaction\":{\"status\":\"failed\"}}";
    private const string LegacyFailedJson = "{\"redaction\":{\"failed\":true}}";

    /// <summary>
    /// Returns the rows of a conversation that are safe to show.
    /// </summary>
    /// <param name="messages">The conversation messages.</param>
    /// <returns>The visible messages in their original order.</returns>
    public static IEnumerable<ConversationMessage> Visible(IEnumerable<ConversationMessage>? messages)
    {
        return messages is null
            ? Enumerable.Empty<ConversationMessage>()
            : messages.Where(message => !IsHidden(message.Metadata));
    }

    /// <summary>
    /// Checks whether a message's stored redaction state keeps it hidden.
    /// </summary>
    /// <param name="metadata">The message metadata.</param>
    /// <returns>True when the row is pending or failed redaction.</returns>
    public static bool IsHidden(JsonDocument? metadata)
    {
        if (metadata is null
            || !metadata.RootElement.TryGetProperty("redaction", out var redaction)
            || redaction.ValueKind != JsonValueKind.Object)
            return false;

        if (redaction.TryGetProperty("status", out var status)
            && status.ValueKind == JsonValueKind.String)
        {
            return string.Equals(status.GetString(), "pending", StringComparison.OrdinalIgnoreCase)
                || string.Equals(status.GetString(), "failed", StringComparison.OrdinalIgnoreCase);
        }

        return redaction.TryGetProperty("failed", out var failed)
            && failed.ValueKind == JsonValueKind.True;
    }

    /// <summary>
    /// The database predicate matching <see cref="IsHidden"/>.
    /// </summary>
    public static Expression<Func<ConversationMessage, bool>> VisiblePredicate => message =>
        message.Metadata == null
        || !(EF.Functions.JsonContains(message.Metadata, PendingJson)
            || EF.Functions.JsonContains(message.Metadata, FailedJson)
            || EF.Functions.JsonContains(message.Metadata, LegacyFailedJson));
}
