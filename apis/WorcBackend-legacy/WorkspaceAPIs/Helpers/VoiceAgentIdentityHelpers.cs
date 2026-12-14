namespace WorkspaceAPIs.Helpers;

/// <summary>Reads the agent identity stored on a persisted conversation row.</summary>
public static class VoiceAgentIdentityHelpers
{
    /// <summary>
    /// Returns the agent flow id from ``metadata.agent``, or null when the row
    /// carries no readable identity.
    /// </summary>
    public static string? ReadAgentId(JsonDocument? metadata)
    {
        if (metadata is null)
            return null;

        var root = metadata.RootElement;
        if (root.ValueKind != JsonValueKind.Object
            || !root.TryGetProperty("agent", out var agent)
            || agent.ValueKind != JsonValueKind.Object
            || !agent.TryGetProperty("id", out var id)
            || id.ValueKind != JsonValueKind.String)
        {
            return null;
        }

        var value = id.GetString()?.Trim();
        return string.IsNullOrEmpty(value) ? null : value;
    }

    /// <summary>
    /// Returns the delegation depth from ``metadata.agent``, or null when the row
    /// carries no readable identity.
    /// </summary>
    public static int? ReadDepth(JsonDocument? metadata)
    {
        if (metadata is null)
            return null;

        var root = metadata.RootElement;
        if (root.ValueKind != JsonValueKind.Object
            || !root.TryGetProperty("agent", out var agent)
            || agent.ValueKind != JsonValueKind.Object
            || !agent.TryGetProperty("depth", out var depth)
            || depth.ValueKind != JsonValueKind.Number
            || !depth.TryGetInt32(out var value))
        {
            return null;
        }

        return value is >= 0 and <= VoiceAgentManagerChainHelpers.MaxManagerDepth
            ? value
            : null;
    }
}
