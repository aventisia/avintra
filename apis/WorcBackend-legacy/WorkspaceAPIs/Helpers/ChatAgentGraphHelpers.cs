using ExecutorLibrary.Helpers;
using ExecutorLibrary.Models;

namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Single-node ChatAgent graph rules shared by publish validation and template normalization,
/// mirroring the studio <c>chat-agent-graph.util.ts</c> contract. The only executable node
/// allowed is the Chat AI node (<c>aiNode</c> named <c>CreateConversationAIAgent</c>);
/// the <c>modelNode</c> support node may remain.
/// </summary>
public static class ChatAgentGraphHelpers
{
    /// <summary>
    /// Name identifying the Chat AI action node.
    /// </summary>
    public const string ChatAgentNodeName = "CreateConversationAIAgent";

    /// <summary>
    /// Input key holding the persona role.
    /// </summary>
    public const string RoleKey = "__Role__Conversation";

    /// <summary>
    /// Input key holding the persona goal.
    /// </summary>
    public const string GoalKey = "__Goal__Conversation";

    /// <summary>
    /// Input key holding the instructions, the agent's whole system prompt before Role and Goal existed.
    /// </summary>
    public const string InstructionsKey = "__Prompt__Conversation";

    /// <summary>
    /// Input key holding the dynamic variable defaults.
    /// </summary>
    public const string VariablesKey = "__Variables__Conversation";

    /// <summary>
    /// Structural node types from the generic agent shape that are never allowed in a ChatAgent.
    /// </summary>
    public static readonly HashSet<string> ForbiddenNodeTypes = new(StringComparer.OrdinalIgnoreCase)
    {
        "triggerNode",
        "plusNode",
        "plusFirstNode",
        "mergeBranchesNode",
        "branchStartNode",
        "branchNode1",
        "branchEndNode",
        "flowEndNode"
    };

    /// <summary>
    /// Validates that a parsed graph satisfies the ChatAgent single-node shape.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <returns>An error message when invalid; otherwise, null.</returns>
    public static string? ValidateChatAgentGraph(ReactFlowDataModel? parsedFlow)
    {
        // Reject missing or empty graphs
        if (parsedFlow?.Nodes == null || parsedFlow.Nodes.Count == 0)
            return "Chat agent must contain a Chat AI node.";

        // The Chat AI node is the only executable node allowed
        var chatNodes = parsedFlow.Nodes.Where(node =>
            string.Equals(node.Type, "aiNode", StringComparison.OrdinalIgnoreCase) &&
            string.Equals(node.Data?.Name, ChatAgentNodeName, StringComparison.OrdinalIgnoreCase)).ToList();

        if (chatNodes.Count == 0)
            return "Chat agent must contain a Chat AI node.";

        if (chatNodes.Count > 1)
            return "Chat agent must contain exactly one Chat AI node.";

        // Structural nodes from the generic agent shape must never be published
        var forbidden = parsedFlow.Nodes.FirstOrDefault(node => ForbiddenNodeTypes.Contains(node.Type ?? string.Empty));
        if (forbidden != null)
            return $"Chat agent cannot contain {forbidden.Type} nodes.";

        // Any other node type is rejected; only the model support node may remain
        var unexpected = parsedFlow.Nodes.FirstOrDefault(node =>
            !string.Equals(node.Type, "aiNode", StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(node.Type, "modelNode", StringComparison.OrdinalIgnoreCase));
        if (unexpected != null)
            return $"Chat agent cannot contain {unexpected.Type} nodes.";

        // Edges must reference surviving nodes
        var nodeIds = new HashSet<string>(parsedFlow.Nodes.Select(node => node.Id), StringComparer.OrdinalIgnoreCase);
        var dangling = (parsedFlow.Edges ?? []).Any(edge =>
            string.IsNullOrWhiteSpace(edge.Source) ||
            string.IsNullOrWhiteSpace(edge.Target) ||
            !nodeIds.Contains(edge.Source) ||
            !nodeIds.Contains(edge.Target));
        if (dangling)
            return "Chat agent contains an edge with a missing source or target.";

        return null;
    }

    /// <summary>
    /// Normalizes a template ChatAgent schema to the single-node shape while preserving all
    /// other fields byte-for-byte. Falls back to the default ChatAgent graph when no Chat AI
    /// node is present or the schema is unparseable.
    /// </summary>
    /// <param name="schema">The template schema JSON.</param>
    /// <param name="fallbackSchema">Default ChatAgent graph used when normalization is impossible.</param>
    /// <returns>A ChatAgent-shaped schema JSON.</returns>
    public static string NormalizeChatAgentSchema(string? schema, string fallbackSchema)
    {
        // Fall back when the schema is missing or unparseable
        JsonObject? root;
        try
        {
            if (string.IsNullOrWhiteSpace(schema))
                return fallbackSchema;

            root = JsonNode.Parse(schema)?.AsObject();
            if (root == null)
                return fallbackSchema;
        }
        catch (System.Text.Json.JsonException)
        {
            return fallbackSchema;
        }
        catch (NotSupportedException)
        {
            return fallbackSchema;
        }

        // Fall back when no Chat AI node exists to preserve
        var nodes = root["nodes"]?.AsArray() ?? root["Nodes"]?.AsArray();
        if (nodes == null)
            return fallbackSchema;

        var hasChatNode = nodes.Any(node =>
            string.Equals(node?["type"]?.GetValue<string>(), "aiNode", StringComparison.OrdinalIgnoreCase) &&
            string.Equals(node?["data"]?["name"]?.GetValue<string>(), ChatAgentNodeName, StringComparison.OrdinalIgnoreCase));
        if (!hasChatNode)
            return fallbackSchema;

        // Remove structural nodes and collect surviving ids
        var survivingIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        for (var i = nodes.Count - 1; i >= 0; i--)
        {
            var type = nodes[i]?["type"]?.GetValue<string>() ?? string.Empty;
            if (ForbiddenNodeTypes.Contains(type))
            {
                nodes.RemoveAt(i);
                continue;
            }

            var id = nodes[i]?["id"]?.GetValue<string>();
            if (!string.IsNullOrWhiteSpace(id))
                survivingIds.Add(id!);
        }

        // Remove edges touching removed nodes
        var edges = root["edges"]?.AsArray() ?? root["Edges"]?.AsArray();
        if (edges != null)
        {
            for (var i = edges.Count - 1; i >= 0; i--)
            {
                var source = edges[i]?["source"]?.GetValue<string>();
                var target = edges[i]?["target"]?.GetValue<string>();
                if (string.IsNullOrWhiteSpace(source) ||
                    string.IsNullOrWhiteSpace(target) ||
                    !survivingIds.Contains(source!) ||
                    !survivingIds.Contains(target!))
                {
                    edges.RemoveAt(i);
                }
            }
        }

        return root.ToJsonString();
    }

    /// <summary>
    /// Parses a ReactFlow object without throwing, returning null when invalid.
    /// ReactFlowHelper.Parse throws InvalidOperationException on malformed JSON.
    /// </summary>
    public static ReactFlowDataModel? TryParseFlow(string? reactFlowObject)
    {
        try
        {
            return ReactFlowHelper.Parse(reactFlowObject);
        }
        catch (InvalidOperationException)
        {
            return null;
        }
        catch (NotSupportedException)
        {
            return null;
        }
    }

    /// <summary>
    /// Reads the provider and model configured on the Chat AI node's conversation
    /// model input. Returns nulls when the graph or its model config is unreadable.
    /// </summary>
    public static (string? Provider, string? Model) GetChatAgentModel(string? reactFlowObject)
    {
        var flow = TryParseFlow(reactFlowObject);
        var chatNode = flow?.Nodes?.FirstOrDefault(node =>
            string.Equals(node.Type, "aiNode", StringComparison.OrdinalIgnoreCase) &&
            string.Equals(node.Data?.Name, ChatAgentNodeName, StringComparison.OrdinalIgnoreCase));

        var input = chatNode?.Data?.Inputs?.FirstOrDefault(item =>
            string.Equals(item.Key, "__ModelConfig__Conversation", StringComparison.OrdinalIgnoreCase) &&
            item.Value is not null)
            ?? chatNode?.Data?.Inputs?.FirstOrDefault(item =>
                string.Equals(item.Key, "__ModelConfig__", StringComparison.OrdinalIgnoreCase) &&
                item.Value is not null);

        if (input?.Value is null)
            return (null, null);

        System.Text.Json.JsonElement config;
        try
        {
            config = input.Value is System.Text.Json.JsonElement element
                ? element
                : System.Text.Json.JsonSerializer.Deserialize<System.Text.Json.JsonElement>(
                    System.Text.Json.JsonSerializer.Serialize(input.Value));
        }
        catch (System.Text.Json.JsonException)
        {
            return (null, null);
        }
        catch (NotSupportedException)
        {
            return (null, null);
        }

        if (config.ValueKind == System.Text.Json.JsonValueKind.String)
        {
            try
            {
                var inner = config.GetString();
                if (string.IsNullOrWhiteSpace(inner))
                    return (null, null);
                config = System.Text.Json.JsonSerializer.Deserialize<System.Text.Json.JsonElement>(inner);
            }
            catch (System.Text.Json.JsonException)
            {
                return (null, null);
            }
            catch (NotSupportedException)
            {
                return (null, null);
            }
        }

        if (config.ValueKind != System.Text.Json.JsonValueKind.Object)
            return (null, null);

        return (
            ReadStringProperty(config, "provider"),
            ReadStringProperty(config, "model"));
    }

    /// <summary>
    /// Reads the skill names configured on the Chat AI node's conversation
    /// skills input. Returns an empty list when the graph or its skills config is unreadable.
    /// </summary>
    public static List<string> GetChatAgentSkills(string? reactFlowObject)
    {
        var flow = TryParseFlow(reactFlowObject);
        var chatNode = flow?.Nodes?.FirstOrDefault(node =>
            string.Equals(node.Type, "aiNode", StringComparison.OrdinalIgnoreCase) &&
            string.Equals(node.Data?.Name, ChatAgentNodeName, StringComparison.OrdinalIgnoreCase));

        var input = chatNode?.Data?.Inputs?.FirstOrDefault(item =>
            string.Equals(item.Key, "__SkillsConfig__Conversation", StringComparison.OrdinalIgnoreCase) &&
            item.Value is not null)
            ?? chatNode?.Data?.Inputs?.FirstOrDefault(item =>
                string.Equals(item.Key, "__SkillsConfig__", StringComparison.OrdinalIgnoreCase) &&
                item.Value is not null);

        if (input?.Value is null)
            return [];

        System.Text.Json.JsonElement config;
        try
        {
            config = input.Value is System.Text.Json.JsonElement element
                ? element
                : System.Text.Json.JsonSerializer.Deserialize<System.Text.Json.JsonElement>(
                    System.Text.Json.JsonSerializer.Serialize(input.Value));
        }
        catch (System.Text.Json.JsonException)
        {
            return [];
        }
        catch (NotSupportedException)
        {
            return [];
        }

        if (config.ValueKind == System.Text.Json.JsonValueKind.String)
        {
            try
            {
                var inner = config.GetString();
                if (string.IsNullOrWhiteSpace(inner))
                    return [];
                config = System.Text.Json.JsonSerializer.Deserialize<System.Text.Json.JsonElement>(inner);
            }
            catch (System.Text.Json.JsonException)
            {
                return [];
            }
            catch (NotSupportedException)
            {
                return [];
            }
        }

        if (config.ValueKind != System.Text.Json.JsonValueKind.Object)
            return [];

        if (!config.TryGetProperty("skills", out var skills) || skills.ValueKind != System.Text.Json.JsonValueKind.Array)
            return [];

        return skills.EnumerateArray()
            .Where(item => item.ValueKind == System.Text.Json.JsonValueKind.String)
            .Select(item => item.GetString()!)
            .Where(name => !string.IsNullOrWhiteSpace(name))
            .Select(name => name.Trim())
            .Distinct(StringComparer.Ordinal)
            .ToList();
    }

    /// <summary>
    /// Whether the Chat AI node's tools include the built-in "Run Python" action.
    /// </summary>
    public static bool ChatAgentRunsPython(string? reactFlowObject)
    {
        var chatNode = TryParseFlow(reactFlowObject)?.Nodes?.FirstOrDefault(node =>
            string.Equals(node.Type, "aiNode", StringComparison.OrdinalIgnoreCase) &&
            string.Equals(node.Data?.Name, ChatAgentNodeName, StringComparison.OrdinalIgnoreCase));
        var value = new[] { "__ToolsConfig__Conversation", "__ToolsConfig__" }
            .Select(key => chatNode?.Data?.Inputs?.FirstOrDefault(item =>
                string.Equals(item.Key, key, StringComparison.OrdinalIgnoreCase) && item.Value is not null)?.Value)
            .FirstOrDefault(found => found is not null);

        return value is not null
            && ResourceFlowAccessHelpers.TryGetToolsArray(System.Text.Json.JsonSerializer.SerializeToNode(value), out var tools)
            && tools!.OfType<System.Text.Json.Nodes.JsonObject>().Any(tool =>
                tool["tool"]?.ToString() == ResourceFlowAccessHelpers.RunPythonToolEntry &&
                tool["actions"] is System.Text.Json.Nodes.JsonArray { Count: > 0 });
    }

    private static string? ReadStringProperty(System.Text.Json.JsonElement element, string name) =>
        element.TryGetProperty(name, out var value) &&
        value.ValueKind == System.Text.Json.JsonValueKind.String
            ? value.GetString()
            : null;
}
