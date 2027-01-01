using System.Runtime.CompilerServices;
using ExecutorLibrary.Helpers;
using WorkspaceAPIs.DTOs;

namespace WorkspaceAPIs.Helpers;

public sealed partial class AutomationEditor
{
    private void CollectReferences(string nodeId, string title, AutomationSetting setting, JsonNode? value)
    {
        if (setting.Kind is AutomationSettingKind.Code or AutomationSettingKind.Credential
            or AutomationSettingKind.Automation)
        {
            return;
        }

        if (!AutomationValueChecks.TryReadReferences(value, out var names))
        {
            Problems.Add($"Step '{title}', setting '{setting.Name}' may only hold typed text and plain "
                + "references such as {{Name}} or {{Name.field}}; calculations go in a Python step.");
            return;
        }

        if (setting.Kind == AutomationSettingKind.VariableList
            && AutomationValueChecks.IsIdentifier(value?.ToString()))
        {
            names.Add(value!.ToString());
        }

        _references.AddRange(names.Select(name => (nodeId, setting.Name, name)));
    }

    private void Finish()
    {
        // IMPORTANT NOTE: a change to a saved canvas can join it into a loop, which must not be walked.
        if (!_canvas.IsReadable())
        {
            Problems.Add(Unreadable);
            return;
        }

        var (visible, loopBound) = Scope();

        foreach (var (nodeId, setting, name) in _references)
        {
            if (_canvas.Node(nodeId) is { } node && !visible.GetValueOrDefault(nodeId, []).Contains(name))
            {
                Problems.Add($"Step '{Title(node)}', setting '{setting}': nothing before this step produces "
                    + $"{{{{{name}}}}}.");
            }
        }

        foreach (var (nodeId, used) in _usedBefore)
        {
            if (nodeId != OutputsId && _canvas.Node(nodeId) == null)
                continue;

            var title = nodeId == OutputsId
                ? "The automation's outputs use"
                : $"Step '{Title(_canvas.Node(nodeId)!)}' uses";
            var available = visible.GetValueOrDefault(nodeId, []);
            Problems.AddRange(Mentions(nodeId)
                .Where(name => used.Contains(name) && !available.Contains(name))
                .Select(name => $"{title} {{{{{name}}}}}, which would no longer come from a step before it."));
        }

        foreach (var node in _canvas.Nodes.Where(node =>
                     _written.Contains(AutomationCanvas.Id(node)) || _moved.Contains(AutomationCanvas.Id(node))))
        {
            if (AutomationCanvas.Data(node)["name"]?.ToString() is "BreakLoopNode" or "ContinueLoopNode"
                && !loopBound.Contains(AutomationCanvas.Id(node)))
            {
                Problems.Add($"Step '{Title(node)}' only works inside a loop.");
            }
        }

        if (Problems.Count > 0)
            return;

        SaveVariables();

        if (FlowValidationHelper.IsValidFlowGraph(ReactFlowHelper.Parse(_canvas.ToJson())!) is { } invalid)
        {
            Problems.Add(invalid);
            return;
        }

        if (_restructured)
        {
            _canvas.Regroup(_groups, _movedSteps);
            _canvas.Layout();
        }
    }

    private (Dictionary<string, HashSet<string>> Visible, HashSet<string> InLoop) Scope()
    {
        var visible = new Dictionary<string, HashSet<string>>();
        var inLoop = new HashSet<string>();
        Walk(_canvas.RootId, InputNames().ToHashSet(StringComparer.OrdinalIgnoreCase), insideLoop: false);
        visible[OutputsId] = AllNames();
        return (visible, inLoop);

        void Walk(string startId, HashSet<string> names, bool insideLoop)
        {
            RuntimeHelpers.EnsureSufficientExecutionStack();
            foreach (var stepId in _canvas.Sequence(startId))
            {
                var node = _canvas.Node(stepId)!;
                visible[stepId] = new(names, StringComparer.OrdinalIgnoreCase);
                if (insideLoop)
                    inLoop.Add(stepId);

                var isLoop = AutomationCanvas.TypeOf(node) == AutomationCanvas.LoopType;
                var inner = new HashSet<string>(names, StringComparer.OrdinalIgnoreCase);
                if (isLoop)
                    inner.UnionWith(Results(node));

                foreach (var sequence in _canvas.SequencesOf(stepId))
                {
                    visible[sequence] = new(names, StringComparer.OrdinalIgnoreCase);
                    Walk(sequence, new(inner, StringComparer.OrdinalIgnoreCase), insideLoop || isLoop);
                }

                if (!isLoop)
                    names.UnionWith(Results(node));
            }
        }
    }

    private Dictionary<string, HashSet<string>> UsedAndAvailable(Dictionary<string, HashSet<string>> visible) =>
        visible.ToDictionary(
            step => step.Key,
            step => Mentions(step.Key).Where(step.Value.Contains).ToHashSet(StringComparer.OrdinalIgnoreCase));

    private HashSet<string> Mentions(string nodeId)
    {
        var values = nodeId == OutputsId
            ? _inputsOutputs.Where(entry => entry?["direction"]?.ToString() == "Output")
                .Select(entry => entry!["defaultValue"])
            : _canvas.Node(nodeId) is { } node
                ? Inputs(AutomationCanvas.Data(node))
                    .Where(input => input["key"]?.ToString() != "Code_python")
                    .Select(input => input["value"])
                : [];

        return values.SelectMany(value =>
                AutomationValueChecks.MentionedNames(value)
                    .Concat(AutomationValueChecks.Strings(value).Where(AutomationValueChecks.IsIdentifier)))
            .ToHashSet(StringComparer.OrdinalIgnoreCase);
    }

    private void SaveVariables()
    {
        var ids = _canvas.Nodes.Select(AutomationCanvas.Id).ToHashSet();

        foreach (var entry in _variables.ToList())
        {
            var nodeId = entry?["nodeId"]?.ToString();
            if (nodeId != FlowVariablesId && (nodeId == null || !ids.Contains(nodeId) || _written.Contains(nodeId)))
                _variables.Remove(entry);
        }

        foreach (var node in _canvas.Nodes.Where(node => _written.Contains(AutomationCanvas.Id(node))))
        {
            var results = Results(node).ToList();
            if (results.Count == 0)
                continue;

            _variables.Add(new JsonObject
            {
                ["nodeId"] = AutomationCanvas.Id(node),
                ["outputs"] = new JsonArray(results.Select(name => (JsonNode)name).ToArray()),
            });
        }
    }

    private void AddInputs(List<AutomationInputDto>? inputs)
    {
        foreach (var input in inputs ?? [])
        {
            var type = string.IsNullOrWhiteSpace(input.Type) ? "text" : input.Type;
            if (!AutomationValueChecks.IsIdentifier(input.Name) || type is not ("text" or "switch"))
            {
                Problems.Add($"Input '{input.Name}': use letters, digits and underscores for the name, "
                    + "and text or switch for the type.");
                continue;
            }

            if (AllNames().Contains(input.Name))
            {
                Problems.Add($"Input '{input.Name}': the name is already in use.");
                continue;
            }

            CheckNoSecret($"Input '{input.Name}'", input.Label, input.DefaultValue);
            if (AutomationValueChecks.HoldsSecret(input.Name, JsonValue.Create(input.DefaultValue ?? "")))
                Problems.Add($"Input '{input.Name}': a password or key can't be given a default from chat.");
            if (!AutomationValueChecks.TryReadReferences(JsonValue.Create(input.DefaultValue ?? ""), out var used)
                || used.Count > 0)
                Problems.Add($"Input '{input.Name}': a default is typed text only.");

            _inputsOutputs.Add(new JsonObject
            {
                ["type"] = type,
                ["name"] = input.Name,
                ["direction"] = "Input",
                ["label"] = input.Label ?? input.Name,
                ["description"] = "",
                ["defaultValue"] = input.DefaultValue ?? "",
                ["required"] = input.Required,
            });

            var entry = _variables.FirstOrDefault(item => item?["nodeId"]?.ToString() == FlowVariablesId);
            if (entry == null)
                _variables.Add(entry = new JsonObject { ["nodeId"] = FlowVariablesId, ["outputs"] = new JsonArray() });
            entry["outputs"]!.AsArray().Add(input.Name);
        }
    }

    private void CheckNoSecret(string where, params string?[] texts)
    {
        if (texts.Any(text => text != null && AutomationValueChecks.LooksSecret(JsonValue.Create(text))))
            Problems.Add($"{where}: this looks like it holds a password or key, which can't come from chat.");
    }

    private IEnumerable<string> InputNames() => _inputsOutputs
        .Where(entry => entry?["direction"]?.ToString() == "Input")
        .Select(entry => entry!["name"]?.ToString() ?? "")
        .Where(name => name.Length > 0);

    private HashSet<string> AllNames() => _canvas.Nodes
        .SelectMany(Results)
        .Concat(InputNames())
        .ToHashSet(StringComparer.OrdinalIgnoreCase);
}
