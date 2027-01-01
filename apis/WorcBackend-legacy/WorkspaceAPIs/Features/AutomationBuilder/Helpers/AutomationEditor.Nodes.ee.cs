using ExecutorLibrary.Helpers;
using WorkspaceAPIs.DTOs;

namespace WorkspaceAPIs.Helpers;

public sealed partial class AutomationEditor
{
    // IMPORTANT NOTE: the engine sets a loop's item names only while it goes through a list.
    private static IEnumerable<string> Results(JsonObject node) =>
        (AutomationCanvas.TypeOf(node) != AutomationCanvas.LoopType
            || InputValue(AutomationCanvas.Data(node), "LoopType")?.ToString() == AutomationStepCatalog.ForEachLoop
                ? node["data"]?["outputs"] as JsonArray ?? []
                : [])
            .Where(output => output?["value"] is JsonObject value && value["enabled"]?.ToString() != "false")
            .Select(output => output!["value"]!["value"]?.ToString() ?? "")
            .Where(name => name.Length > 0);

    private static IEnumerable<(string Key, string Name)> ResultNames(
        AutomationStepDefinition definition,
        JsonObject node,
        string stepName)
    {
        if (definition.NodeType != AutomationCanvas.LoopType)
            return definition.Results.Select(key => (key, $"{stepName}_{key}"));

        var item = ("ItemVariableName", $"{stepName}_CurrentItem");
        var index = ("ItemIndexVariableName", $"{stepName}_CurrentItemIndex");
        return InputValue(AutomationCanvas.Data(node), "LoopType")?.ToString() == AutomationStepCatalog.ForEachLoop
            ? [item, index]
            : [item];
    }

    private static void AlignLoopResults(JsonObject node)
    {
        var data = AutomationCanvas.Data(node);
        if (data["outputs"] is not JsonArray outputs)
            return;

        var index = outputs.FirstOrDefault(output => output?["key"]?.ToString() == "ItemIndexVariableName");
        var item = outputs.FirstOrDefault(output => output?["key"]?.ToString() == "ItemVariableName");
        var isForEach = InputValue(data, "LoopType")?.ToString() == AutomationStepCatalog.ForEachLoop;

        if (!isForEach && index != null)
        {
            outputs.Remove(index);
        }
        else if (isForEach && index == null && item?["value"]?["value"]?.ToString() is { Length: > 0 } itemName)
        {
            outputs.Add(new JsonObject
            {
                ["key"] = "ItemIndexVariableName",
                ["value"] = new JsonObject { ["value"] = itemName + "Index", ["enabled"] = true },
            });
        }
    }

    private AutomationStepDefinition? DefinitionOf(JsonObject node)
    {
        var name = node["data"]?["name"]?.ToString();

        return AutomationCanvas.TypeOf(node) switch
        {
            AutomationCanvas.BranchType => name == ConditionalBranch.Name ? ConditionalBranch : null,
            "cloudConnectorNode" => name == null ? null : _resources.FindConnector(name),
            var type => AutomationStepCatalog.FindByNodeName(name) is { } step && step.NodeType == type
                ? step
                : null,
        };
    }

    private static string Title(JsonObject node) =>
        node["data"]?["label"]?.ToString() ?? node["data"]?["name"]?.ToString() ?? AutomationCanvas.Id(node);

    private static bool IsBlank(JsonNode? value) => value switch
    {
        null => true,
        JsonArray array => array.Count == 0,
        _ => value.ToString().Length == 0,
    };

    private static bool IsShown(
        AutomationSetting setting,
        AutomationStepDefinition definition,
        Dictionary<string, JsonNode?> values)
    {
        if (setting.ShownWhen == null)
            return true;

        bool Holds((string Field, string Value) condition)
        {
            var chosen = values.GetValueOrDefault(condition.Field)
                ?? definition.Settings.FirstOrDefault(item => item.Name == condition.Field)?.Default;
            return string.Equals(chosen?.ToString(), condition.Value, StringComparison.OrdinalIgnoreCase);
        }

        return setting.ShownWhenAny ? setting.ShownWhen.Any(Holds) : setting.ShownWhen.All(Holds);
    }

    private static Dictionary<string, JsonNode?> Read(JsonObject node, AutomationStepDefinition definition)
    {
        var data = AutomationCanvas.Data(node);
        var values = new Dictionary<string, JsonNode?>();

        foreach (var setting in definition.Settings)
        {
            var value = (definition.Type, setting.Name) switch
            {
                (AutomationStepCatalog.TextAi, "Prompt") => InputValue(data, TextAiPrompt),
                (AutomationStepCatalog.TextAi, _) =>
                    (InputValue(data, TextAiModel) as JsonObject)?[TextAiModelKeys[setting.Name]],
                (AutomationStepCatalog.CallAgent, "Automation") => data["selectedAgent"]?["flowId"],
                (AutomationStepCatalog.CallAgent, _) => new JsonArray(Inputs(data)
                    .Where(input => input["key"]?.ToString().StartsWith('_') == false)
                    .Select(input => (JsonNode)new JsonObject
                    {
                        ["name"] = input["key"]!.ToString(),
                        ["value"] = input["value"]?.ToString() ?? "",
                    })
                    .ToArray()),
                _ => InputValue(data, setting.Name),
            };

            if (value != null)
                values[setting.Name] = value;
        }

        return values;
    }

    private void Store(JsonObject node, AutomationStepDefinition definition, string name, JsonNode? value)
    {
        var data = AutomationCanvas.Data(node);

        if (definition.Type == AutomationStepCatalog.TextAi)
        {
            if (name == "Prompt")
            {
                SetInput(data, TextAiPrompt, value?.DeepClone());
                return;
            }

            var model = InputValue(data, TextAiModel)?.DeepClone() as JsonObject ?? new JsonObject();
            model[TextAiModelKeys[name]] = value?.DeepClone() ?? "";
            SetInput(data, TextAiModel, model);
        }
        else if (definition.Type == AutomationStepCatalog.CallAgent)
        {
            if (name == "Automation")
            {
                if (value == null || !_resources.Automations.TryGetValue(Guid.Parse(value.ToString()), out var target))
                {
                    data.Remove("selectedAgent");
                    return;
                }

                foreach (var input in Inputs(data).Where(input =>
                             input["key"]?.ToString() is { } key && !key.StartsWith('_')
                             && !target.Inputs.Contains(key, StringComparer.Ordinal)).ToList())
                {
                    data["inputs"]!.AsArray().Remove(input);
                }

                data["selectedAgent"] = new JsonObject
                {
                    ["id"] = target.VersionId.ToString(),
                    ["flowId"] = target.FlowId.ToString(),
                    ["name"] = target.Name,
                    ["versionNumber"] = target.VersionNumber,
                };
                return;
            }

            foreach (var input in Inputs(data).Where(input => input["key"]?.ToString().StartsWith('_') == false).ToList())
                data["inputs"]!.AsArray().Remove(input);

            var declared = CalledBy(node)?.Inputs ?? [];
            foreach (var row in (value as JsonArray ?? []).OfType<JsonObject>())
            {
                var key = row["name"]!.ToString();
                if (!declared.Contains(key, StringComparer.Ordinal))
                    Problems.Add($"Step '{Title(node)}': the automation it calls has no input '{key}'.");
                SetInput(data, key, row["value"]!.DeepClone());
            }
        }
        else
        {
            SetInput(data, name, value?.DeepClone());
        }
    }

    private AutomationCallTarget? CalledBy(JsonObject node) =>
        Guid.TryParse(AutomationCanvas.Data(node)["selectedAgent"]?["flowId"]?.ToString(), out var flowId)
            ? _resources.Automations.GetValueOrDefault(flowId)
            : null;

    private static void AddTextAiDefaults(JsonObject data)
    {
        SetInput(data, "Files", "");
        SetInput(data, TextAiModel, new JsonObject
        {
            ["provider"] = DefaultProvider,
            ["credential_name"] = "",
            ["model"] = DefaultModel,
            ["is_json_output"] = true,
            ["max_output_tokens"] = null,
        });
        SetInput(data, "__KbConfig__Inferencing", new JsonObject
        {
            ["knowledgeBase"] = new JsonArray(),
            ["retrievalType"] = "Basic",
            ["sourceThreshold"] = 0.1,
            ["numberOfChunks"] = 5,
        });
        SetInput(data, "__SkillsConfig__Inferencing", new JsonObject { ["skills"] = new JsonArray() });
        SetInput(data, "__ToolsConfig__Inferencing", new JsonArray());
        SetInput(data, "useJSONSchema", false);
    }

    private static IEnumerable<JsonObject> Inputs(JsonObject data) =>
        (data["inputs"] as JsonArray ?? []).OfType<JsonObject>();

    private static JsonNode? InputValue(JsonObject data, string key) =>
        Inputs(data).FirstOrDefault(input => input["key"]?.ToString() == key)?["value"];

    private static void SetInput(JsonObject data, string key, JsonNode? value)
    {
        var inputs = data["inputs"] as JsonArray ?? (JsonArray)(data["inputs"] = new JsonArray());
        var existing = Inputs(data).FirstOrDefault(input => input["key"]?.ToString() == key);

        if (value == null)
        {
            if (existing != null)
                inputs.Remove(existing);
        }
        else if (existing != null)
        {
            existing["value"] = value;
        }
        else
        {
            inputs.Add(new JsonObject { ["key"] = key, ["value"] = value });
        }
    }

    private static JsonArray ParseArray(string? json) =>
        string.IsNullOrWhiteSpace(json) ? [] : JsonNode.Parse(json) as JsonArray ?? [];
}
