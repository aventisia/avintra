namespace WorkspaceAPIs.Features.Chats.AdminAssistChat.Helpers;

/// <summary>
/// Aggregates the per-message redaction audit stored in conversation metadata.
/// </summary>
public static class AdminConversationHelpers
{
    /// <summary>
    /// Builds the conversation-wide redaction audit, or null when no message recorded one.
    /// </summary>
    /// <param name="messages">The conversation messages.</param>
    /// <returns>The aggregated audit, or null when no redactions were recorded.</returns>
    public static RedactionAuditDto? BuildRedactionAudit(IEnumerable<ConversationMessage>? messages)
    {
        if (messages is null)
            return null;

        var categories = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        long total = 0;

        foreach (var message in messages)
        {
            if (message.Metadata is null)
                continue;

            if (!message.Metadata.RootElement.TryGetProperty("redaction", out var redaction)
                || redaction.ValueKind != JsonValueKind.Object)
                continue;

            if (!redaction.TryGetProperty("categories", out var counts)
                || counts.ValueKind != JsonValueKind.Object)
                continue;

            foreach (var property in counts.EnumerateObject())
            {
                if (property.Value.ValueKind != JsonValueKind.Number
                    || !property.Value.TryGetInt64(out var count)
                    || count <= 0)
                    continue;

                var name = property.Name.ToLowerInvariant();
                categories[name] = (int)Math.Min(int.MaxValue, categories.GetValueOrDefault(name) + count);
                total += count;
            }
        }

        return total == 0
            ? null
            : new RedactionAuditDto
            {
                Categories = categories,
                Total = (int)Math.Min(int.MaxValue, total),
            };
    }
}
