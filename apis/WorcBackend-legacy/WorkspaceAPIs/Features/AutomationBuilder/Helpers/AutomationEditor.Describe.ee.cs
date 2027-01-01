using System.Runtime.CompilerServices;
using ExecutorLibrary.Helpers;
using WorkspaceAPIs.DTOs;

namespace WorkspaceAPIs.Helpers;

public sealed partial class AutomationEditor
{
    public JsonArray Describe() => Describe(_canvas.RootId);

    public JsonArray DescribeInputs() => new(_inputsOutputs
        .Where(entry => entry?["direction"]?.ToString() == "Input")
        .Select(entry =>
        {
            var input = entry!.DeepClone();
            if (AutomationValueChecks.HoldsSecret(input["name"]?.ToString() ?? "", input["defaultValue"])
                || AutomationValueChecks.LooksSecret(input["defaultValue"]))
            {
                input["defaultValue"] = Hidden;
            }

            return input;
        })
        .ToArray());

    private JsonArray Describe(string sequenceStartId)
    {
        RuntimeHelpers.EnsureSufficientExecutionStack();
        return new(_canvas.Sequence(sequenceStartId)
            .Select(stepId => (JsonNode)DescribeStep(_canvas.Node(stepId)!))
            .ToArray());
    }

    private JsonObject DescribeStep(JsonObject node)
    {
        var id = AutomationCanvas.Id(node);
        var data = AutomationCanvas.Data(node);
        var definition = DefinitionOf(node);
        var step = new JsonObject
        {
            ["stepId"] = id,
            ["type"] = definition?.Type ?? data["name"]?.ToString(),
            ["label"] = data["label"]?.ToString(),
            ["canChange"] = definition != null,
            ["results"] = new JsonArray(Results(node).Select(name => (JsonNode)name).ToArray()),
        };

        if (definition != null)
            step["settings"] = DescribeSettings(node, definition);

        if (AutomationCanvas.TypeOf(node) == AutomationCanvas.LoopType)
        {
            step["steps"] = Describe(_canvas.SequencesOf(id).Single());
        }
        else if (AutomationCanvas.TypeOf(node) == AutomationCanvas.RouterType)
        {
            step["branches"] = new JsonArray(_canvas.SequencesOf(id)
                .Select(branchId =>
                {
                    var branch = _canvas.Node(branchId)!;
                    var isDefault = data["defaultBranchNodeId"]?.ToString() == branchId;
                    var described = new JsonObject
                    {
                        ["branchId"] = branchId,
                        ["label"] = AutomationCanvas.Data(branch)["label"]?.ToString(),
                        ["isDefault"] = isDefault,
                        ["steps"] = Describe(branchId),
                    };
                    if (!isDefault && DefinitionOf(branch) is { } conditions)
                        described["settings"] = DescribeSettings(branch, conditions);
                    return (JsonNode)described;
                })
                .ToArray());
        }

        return step;
    }

    // IMPORTANT NOTE: passwords, tokens and anything that looks like one never leave the server.
    private JsonObject DescribeSettings(JsonObject node, AutomationStepDefinition definition)
    {
        var values = Read(node, definition);
        var described = new JsonObject();

        foreach (var setting in definition.Settings.Where(setting =>
                     setting.Kind is not (AutomationSettingKind.Secret or AutomationSettingKind.StudioOnly)
                     && IsShown(setting, definition, values)))
        {
            if (values.GetValueOrDefault(setting.Name) is { } value && !IsBlank(value))
            {
                described[setting.Name] = AutomationValueChecks.LooksSecret(value)
                    ? Hidden
                    : value.DeepClone();
            }
        }

        return described;
    }
}
