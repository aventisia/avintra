using ExecutorLibrary.Helpers;
using WorkspaceAPIs.DTOs;

namespace WorkspaceAPIs.Helpers;

public sealed partial class AutomationEditor
{
    private void Add(AutomationOperationDto operation)
    {
        if (operation.Step == null)
        {
            Problems.Add("add needs a step.");
            return;
        }

        _restructured = true;
        if (Place(operation, moving: null) is { } place)
            AddStep(operation.Step, place.SequenceStartId, place.AfterStepId, depth: 0);
    }

    private void Change(AutomationOperationDto operation)
    {
        if (Resolve(operation.StepId) is not { } node)
            return;

        if (DefinitionOf(node) is not { } definition)
        {
            Problems.Add($"Step '{Title(node)}': chat can't change this kind of step.");
            return;
        }

        if (operation.Label != null)
        {
            CheckNoSecret($"Step '{Title(node)}'", operation.Label);
            AutomationCanvas.Data(node)["label"] = operation.Label;
        }

        Write(node, definition, operation.Settings, isNew: false);
    }

    private void Move(AutomationOperationDto operation)
    {
        if (Resolve(operation.StepId) is not { } node || !Splices(node))
            return;

        var id = AutomationCanvas.Id(node);
        var subtree = _canvas.Subtree(id);
        if (Place(operation, subtree) is not { } place)
            return;

        _restructured = true;
        _canvas.Unlink(id);
        _canvas.Link(place.SequenceStartId, place.AfterStepId, id);
        _moved.UnionWith(subtree);
        _movedSteps.Add(id);
    }

    private void Remove(AutomationOperationDto operation)
    {
        if (Resolve(operation.StepId) is not { } node || !Splices(node))
            return;

        var id = AutomationCanvas.Id(node);
        var subtree = _canvas.Subtree(id);
        _restructured = true;
        _canvas.Unlink(id);
        _canvas.RemoveNodes(subtree);
    }

    private void AddBranch(AutomationOperationDto operation)
    {
        if (Resolve(operation.StepId) is not { } router)
            return;

        if (AutomationCanvas.TypeOf(router) != AutomationCanvas.RouterType || operation.Branch == null)
        {
            Problems.Add("addBranch needs the stepId of a Router and a branch.");
            return;
        }

        _restructured = true;
        var branchId = _canvas.AddBranch(AutomationCanvas.Id(router), operation.Branch.Label ?? "Branch",
            isDefault: false);
        FillBranch(branchId, operation.Branch, depth: 0);
    }

    private void RemoveBranch(AutomationOperationDto operation)
    {
        if (Resolve(operation.StepId) is not { } branch)
            return;

        var branchId = AutomationCanvas.Id(branch);
        var router = _canvas.Nodes.FirstOrDefault(node =>
            AutomationCanvas.TypeOf(node) == AutomationCanvas.RouterType
            && _canvas.SequencesOf(AutomationCanvas.Id(node)).Contains(branchId));

        if (router == null
            || AutomationCanvas.Data(router)["defaultBranchNodeId"]?.ToString() == branchId
            || _canvas.SequencesOf(AutomationCanvas.Id(router)).Count <= 2)
        {
            Problems.Add("removeBranch needs the id of a Router branch that is neither the default one "
                + "nor the only other one.");
            return;
        }

        _restructured = true;
        _canvas.RemoveBranch(AutomationCanvas.Id(router), branchId);
    }

    private (string SequenceStartId, string? AfterStepId)? Place(
        AutomationOperationDto operation,
        HashSet<string>? moving)
    {
        var anchor = operation.After ?? operation.Inside;
        if (string.IsNullOrWhiteSpace(anchor) || (operation.After != null && operation.Inside != null))
        {
            Problems.Add($"{operation.Op} needs either after (a step) or inside (\"start\", a loop or a branch).");
            return null;
        }

        if (operation.Inside == "start")
            return (_canvas.RootId, null);

        if (Resolve(anchor) is not { } node)
            return null;

        var id = AutomationCanvas.Id(node);
        if (moving?.Contains(id) == true)
        {
            Problems.Add("A step can't be moved into or after itself.");
            return null;
        }

        if (operation.After != null)
        {
            if (_canvas.SequenceStartOf(id) is { } start && Splices(node))
                return (start, id);

            Problems.Add($"Nothing can be placed after '{Title(node)}'.");
            return null;
        }

        var sequence = AutomationCanvas.TypeOf(node) switch
        {
            AutomationCanvas.BranchType => id,
            AutomationCanvas.LoopType => _canvas.SequencesOf(id).FirstOrDefault(),
            _ => null,
        };

        if (sequence == null)
        {
            Problems.Add($"'{Title(node)}' holds no steps; name a loop or a branch.");
            return null;
        }

        return (sequence, null);
    }

    private bool Splices(JsonObject node)
    {
        if (AutomationCanvas.IsStep(node) && _canvas.CanSplice(AutomationCanvas.Id(node)))
            return true;

        Problems.Add($"Step '{Title(node)}' is connected in a way only Studio can change.");
        return false;
    }

    private JsonObject? Resolve(string? reference)
    {
        var node = reference == null
            ? null
            : _canvas.Node(_newNames.GetValueOrDefault(reference) ?? reference);

        if (node == null)
            Problems.Add($"There is no step '{reference}' in this automation.");

        return node;
    }

    private void AppendSteps(List<AutomationStepDto>? steps, string sequenceStartId, int depth = 0)
    {
        var after = _canvas.Sequence(sequenceStartId).LastOrDefault();

        foreach (var step in steps ?? [])
            after = AddStep(step, sequenceStartId, after, depth) ?? after;
    }

    private string? AddStep(AutomationStepDto step, string sequenceStartId, string? afterStepId, int depth)
    {
        if (++_added > MaxSteps || depth > 8)
        {
            if (_added == MaxSteps + 1 || depth > 8)
                Problems.Add($"A plan holds at most {MaxSteps} steps, nested at most 8 deep.");
            return null;
        }

        if (_resources.Find(step.Type) is not { } definition)
        {
            Problems.Add($"Step '{step.Name}': '{step.Type}' is not a step chat can use.");
            return null;
        }

        if (!AutomationValueChecks.IsIdentifier(step.Name) || step.Name.Length > 40)
        {
            Problems.Add($"Step '{step.Name}': a step name is up to 40 letters, digits and underscores, "
                + "starting with a letter.");
            return null;
        }

        CheckNoSecret($"Step '{step.Name}'", step.Name, step.Label);

        var data = new JsonObject
        {
            ["type"] = definition.NodeType,
            ["name"] = definition.Name,
            ["label"] = step.Label ?? definition.Label,
            ["inputs"] = new JsonArray(),
            ["outputs"] = new JsonArray(),
        };
        if (definition.Icon != null)
            data["icon"] = definition.Icon;
        if (definition.Img != null)
            data["img"] = definition.Img;
        if (definition.SupportedPlatforms != null)
            data["supportedPlatforms"] = new JsonArray(definition.SupportedPlatforms
                .Select(platform => (JsonNode)platform).ToArray());

        var node = AutomationCanvas.NewStep(definition.NodeType, data);
        var id = AutomationCanvas.Id(node);
        if (!_newNames.TryAdd(step.Name, id))
        {
            Problems.Add($"Two steps are named '{step.Name}'.");
            return null;
        }

        var taken = AllNames();
        _canvas.AddNodes(node);

        var isRouter = definition.NodeType == AutomationCanvas.RouterType;
        var isLoop = definition.NodeType == AutomationCanvas.LoopType;
        var branches = isRouter
            ? _canvas.AddRouterParts(id, (step.Branches ?? []).Select(branch => branch.Label ?? "Branch"))
            : [];
        var body = isLoop ? _canvas.AddLoopParts(id) : null;
        if (definition.NodeType == "aiNode")
            _canvas.AddModelNode(id);

        _canvas.Link(sequenceStartId, afterStepId, id);

        if (isRouter)
            SetInput(data, "ConditionalMode", "SwitchCase");
        if (definition.Type == AutomationStepCatalog.TextAi)
            AddTextAiDefaults(data);

        Write(node, definition, step.Settings, isNew: true);

        foreach (var (key, name) in ResultNames(definition, node, step.Name))
        {
            if (taken.Contains(name))
                Problems.Add($"Step '{step.Name}': the name {name} is already in use; pick another step name.");

            data["outputs"]!.AsArray().Add(new JsonObject
            {
                ["key"] = key,
                ["value"] = new JsonObject { ["value"] = name, ["enabled"] = true },
            });
        }

        if (isRouter)
        {
            if (step.Branches is not { Count: > 0 })
                Problems.Add($"Step '{step.Name}': a Router needs at least one branch with conditions.");

            for (var index = 0; index < (step.Branches?.Count ?? 0); index++)
                FillBranch(branches[index], step.Branches![index], depth);

            AppendSteps(step.DefaultSteps, branches[^1], depth + 1);
        }
        else if (step.Branches != null || step.DefaultSteps != null)
        {
            Problems.Add($"Step '{step.Name}': only a Router has branches.");
        }

        if (body != null)
            AppendSteps(step.Steps, body, depth + 1);
        else if (step.Steps != null)
            Problems.Add($"Step '{step.Name}': only a loop holds steps.");

        return id;
    }

    private void FillBranch(string branchId, AutomationBranchDto branch, int depth)
    {
        CheckNoSecret("A branch", branch.Label);

        var settings = branch.Conditions == null
            ? null
            : new JsonObject { ["Conditions"] = branch.Conditions.DeepClone() };
        Write(_canvas.Node(branchId)!, ConditionalBranch, settings, isNew: true);
        AppendSteps(branch.Steps, branchId, depth + 1);
    }
}
