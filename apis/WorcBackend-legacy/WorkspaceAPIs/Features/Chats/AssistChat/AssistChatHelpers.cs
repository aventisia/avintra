namespace WorkspaceAPIs.Helpers;

public static class AssistChatHelpers
{
    public static List<string> GetChatDefaultActions(string? historyReactFlowObject, string? reactFlowObject)
    {
        var fromHistory = FlowDefinitionUtil.GetDefaultActions(historyReactFlowObject);
        if (fromHistory.Count > 0)
            return fromHistory;

        var fromCurrent = FlowDefinitionUtil.GetDefaultActions(reactFlowObject);
        if (fromCurrent.Count > 0)
            return fromCurrent;

        var fromHistoryNodes = ParseNodeDefaultActions(historyReactFlowObject);
        if (fromHistoryNodes.Count > 0)
            return fromHistoryNodes;

        return ParseNodeDefaultActions(reactFlowObject);
    }

    private static List<string> ParseNodeDefaultActions(string? reactFlowObject)
    {
        if (string.IsNullOrWhiteSpace(reactFlowObject))
            return [];

        try
        {
            using var document = JsonDocument.Parse(reactFlowObject);
            var root = document.RootElement;
            if (root.ValueKind != JsonValueKind.Object)
                return [];

            if (!TryGetProperty(root, "nodes", out var nodes) || nodes.ValueKind != JsonValueKind.Array)
                return [];

            foreach (var node in nodes.EnumerateArray())
            {
                if (node.ValueKind != JsonValueKind.Object)
                    continue;

                if (!TryGetProperty(node, "data", out var data) || data.ValueKind != JsonValueKind.Object)
                    continue;

                var name = TryGetString(data, "name");
                if (!string.Equals(name, ChatAgentGraphHelpers.ChatAgentNodeName, StringComparison.OrdinalIgnoreCase))
                    continue;

                if (!TryGetProperty(data, "inputs", out var inputs) || inputs.ValueKind != JsonValueKind.Array)
                    return [];

                foreach (var input in inputs.EnumerateArray())
                {
                    if (input.ValueKind != JsonValueKind.Object)
                        continue;

                    var key = TryGetString(input, "key");
                    if (!string.Equals(key, "__RecommendedActionsConfig__Conversation", StringComparison.OrdinalIgnoreCase))
                        continue;

                    if (!TryGetProperty(input, "value", out var value) || value.ValueKind != JsonValueKind.Object)
                        return [];

                    if (!TryGetProperty(value, "defaultActions", out var actions) || actions.ValueKind != JsonValueKind.Array)
                        return [];

                    var result = new List<string>(actions.GetArrayLength());
                    foreach (var item in actions.EnumerateArray())
                    {
                        var action = item.ValueKind == JsonValueKind.String ? item.GetString() : null;
                        if (!string.IsNullOrWhiteSpace(action))
                            result.Add(action!.Trim());
                    }

                    return result;
                }

                return [];
            }

            return [];
        }
        catch (System.Text.Json.JsonException)
        {
            return [];
        }
    }

    private static bool TryGetProperty(JsonElement element, string name, out JsonElement value)
    {
        if (element.TryGetProperty(name, out value))
            return true;

        foreach (var property in element.EnumerateObject())
        {
            if (string.Equals(property.Name, name, StringComparison.OrdinalIgnoreCase))
            {
                value = property.Value;
                return true;
            }
        }

        value = default;
        return false;
    }

    private static string? TryGetString(JsonElement element, string name) =>
        TryGetProperty(element, name, out var value) && value.ValueKind == JsonValueKind.String
            ? value.GetString()
            : null;
}
