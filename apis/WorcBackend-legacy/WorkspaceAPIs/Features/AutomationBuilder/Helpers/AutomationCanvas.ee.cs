using System.Runtime.CompilerServices;
namespace WorkspaceAPIs.Helpers;

/// <summary>
/// The Studio canvas of one automation. Steps form sequences that start at the Start step, a loop body
/// or a Router branch; every change splices a sequence the way Studio's own editor does.
/// </summary>
public sealed partial class AutomationCanvas
{
    public const string TriggerType = "triggerNode";
    public const string RouterType = "conditionalNode";
    public const string LoopType = "forLoopNode";
    public const string BranchType = "branchNode1";
    private const string PlusFirstType = "plusFirstNode";
    private const string PlusType = "plusNode";
    private const string BranchStartType = "branchStartNode";
    private const string BranchEndType = "branchEndNode";
    private const string MergeType = "mergeBranchesNode";
    private const string FlowEndType = "flowEndNode";
    private const string ModelType = "modelNode";
    private const string LoopBackType = "loopBack";

    private const int MaxDepth = 32;

    private const double LaneHeight = 64;
    private const double LaneGap = 132;
    private const double RankGap = 64;

    private readonly JsonObject _canvas;

    private AutomationCanvas(JsonObject canvas) => _canvas = canvas;

    public static AutomationCanvas Parse(string? reactFlowObject) =>
        new(JsonNode.Parse(string.IsNullOrWhiteSpace(reactFlowObject) ? "{}" : reactFlowObject)!.AsObject());

    /// <summary>A canvas holding only the Start step.</summary>
    public static AutomationCanvas Empty()
    {
        var trigger = NewNode(TriggerType, new JsonObject
        {
            ["type"] = TriggerType,
            ["category"] = "Triggers",
            ["name"] = "manualTrigger",
            ["label"] = "Manual trigger",
            ["description"] = "Start your flow clicking the execute button",
            ["icon"] = "ManualTriggerIcon",
        });
        trigger["sourcePosition"] = "right";
        trigger["deletable"] = false;

        var canvas = new AutomationCanvas(new JsonObject
        {
            ["nodes"] = new JsonArray(trigger),
            ["edges"] = new JsonArray(),
            ["viewport"] = new JsonObject { ["x"] = 0, ["y"] = 0, ["zoom"] = 1 },
        });
        canvas.AddRootPlaceholder(Id(trigger));
        return canvas;
    }

    public string ToJson() => _canvas.ToJsonString();

    /// <summary>The ids of the nodes and edges a change removes or rewrites; moving a node is neither.</summary>
    public static HashSet<string> Altered(string? before, string? after)
    {
        static Dictionary<string, string> Items(AutomationCanvas canvas) =>
            canvas.Nodes.Concat(canvas.Edges).ToDictionary(
                Id,
                item =>
                {
                    var copy = item.DeepClone().AsObject();
                    copy.Remove("position");
                    return copy.ToJsonString();
                });

        var kept = Items(Parse(after));
        return Items(Parse(before))
            .Where(item => !kept.TryGetValue(item.Key, out var now) || now != item.Value)
            .Select(item => item.Key)
            .ToHashSet(StringComparer.OrdinalIgnoreCase);
    }

    public IEnumerable<JsonObject> Nodes => List("nodes").OfType<JsonObject>();

    public IEnumerable<JsonObject> Edges => List("edges").OfType<JsonObject>();

    public static string Id(JsonObject item) => item["id"]!.GetValue<string>();

    public static string TypeOf(JsonObject? node) => node?["type"]?.GetValue<string>() ?? "";

    public static JsonObject Data(JsonObject node) =>
        node["data"] as JsonObject ?? (JsonObject)(node["data"] = new JsonObject());

    public JsonObject? Node(string? id) => Nodes.FirstOrDefault(node => Id(node) == id);

    public string RootId => Id(Nodes.First(node => TypeOf(node) == TriggerType));

    public static bool IsStep(JsonObject? node) =>
        TypeOf(node) is not ("" or TriggerType or PlusFirstType or PlusType or BranchStartType
            or BranchEndType or BranchType or MergeType or FlowEndType or ModelType);

    /// <summary>The node a step's sequence continues from: its merge node for a Router or Loop.</summary>
    public string ExitOf(string stepId) =>
        Data(Node(stepId)!)["mergeBranchesNodeId"]?.GetValue<string>() ?? stepId;

    /// <summary>
    /// False unless the steps form one tree of sequences from a Start step, each connected to at most one
    /// next step. Nothing else may be walked: a saved canvas can hold loops that never end.
    /// </summary>
    public bool IsReadable()
    {
        if (Nodes.All(node => TypeOf(node) != TriggerType))
            return false;

        var seen = new HashSet<string>();
        var starts = new Stack<(string Id, int Depth)>([(RootId, 0)]);

        while (starts.TryPop(out var start))
        {
            if (start.Depth > MaxDepth || !seen.Add(start.Id) || !StartsSequence(Node(start.Id))
                || ChainEdges(start.Id).Count() > 1)
            {
                return false;
            }

            var last = start.Id;
            foreach (var stepId in Sequence(start.Id))
            {
                var sequences = SequencesOf(stepId);
                last = ExitOf(stepId);
                if (!seen.Add(stepId) || ChainEdges(last).Count() > 1
                    || (TypeOf(Node(stepId)) == LoopType && sequences.Count != 1))
                {
                    return false;
                }

                foreach (var sequence in sequences)
                    starts.Push((sequence, start.Depth + 1));
            }

            if (ChainEdge(last) is { } edge
                && Node(edge["target"]!.GetValue<string>()) is var after
                && (IsStep(after) || StartsSequence(after)))
            {
                return false;
            }
        }

        return true;
    }

    private static bool StartsSequence(JsonObject? node) =>
        TypeOf(node) is TriggerType or BranchStartType or BranchType;

    /// <summary>The ids of the steps of the sequence that begins at a Start step, loop body or branch.</summary>
    public List<string> Sequence(string startId)
    {
        var steps = new List<string>();
        var current = startId;
        if (!StartsSequence(Node(startId)))
            return steps;

        while (ChainEdge(current) is { } edge
            && Node(edge["target"]!.GetValue<string>()) is var next
            && IsStep(next)
            && !steps.Contains(Id(next!)))
        {
            steps.Add(Id(next!));
            current = ExitOf(Id(next!));
        }

        return steps;
    }

    /// <summary>The sequences a step contains: a loop's body, or a Router's branches.</summary>
    public List<string> SequencesOf(string stepId)
    {
        var node = Node(stepId)!;
        return TypeOf(node) switch
        {
            RouterType => Data(node)["branches"] is JsonArray branches
                ? branches.Select(branch => branch!.GetValue<string>()).ToList()
                : [],
            LoopType => Edges
                .Where(edge => edge["source"]!.GetValue<string>() == stepId)
                .Select(edge => edge["target"]!.GetValue<string>())
                .Where(target => TypeOf(Node(target)) == BranchStartType)
                .ToList(),
            _ => [],
        };
    }

    public string? SequenceStartOf(string stepId) =>
        Nodes
            .Where(node => TypeOf(node) is TriggerType or BranchStartType or BranchType)
            .Select(Id)
            .FirstOrDefault(start => Sequence(start).Contains(stepId));

    /// <summary>True when the step sits in one place of one sequence, so it can be moved or removed.</summary>
    public bool CanSplice(string stepId) =>
        SequenceStartOf(stepId) != null
        && ChainEdges(ExitOf(stepId)).Count() <= 1
        && IncomingChainEdges(stepId).Count() == 1;

    public void AddNodes(params JsonObject[] nodes)
    {
        foreach (var node in nodes)
            List("nodes").Add(node);
    }

    /// <summary>Places an unlinked step after another step of a sequence, or first in it.</summary>
    public void Link(string sequenceStartId, string? afterStepId, string stepId)
    {
        var previous = afterStepId == null ? sequenceStartId : ExitOf(afterStepId);
        string? next = null;

        if (ChainEdge(previous) is { } edge)
        {
            next = edge["target"]!.GetValue<string>();
            List("edges").Remove(edge);

            var target = Node(next);
            if (TypeOf(target) is PlusType or PlusFirstType)
            {
                var onward = ChainEdge(next);
                var afterPlaceholder = onward?["target"]!.GetValue<string>();
                RemoveNodes([next]);

                if (TypeOf(target) == PlusFirstType)
                {
                    var end = NewSupport(FlowEndType);
                    AddNodes(end);
                    afterPlaceholder = Id(end);
                }

                next = afterPlaceholder;
            }
        }

        AddEdge(PlusEdge(previous, stepId));
        if (next != null)
            AddEdge(PlusEdge(ExitOf(stepId), next));
    }

    /// <summary>Takes a step, with everything inside it, out of its sequence and closes the gap.</summary>
    public void Unlink(string stepId)
    {
        var sequenceStart = SequenceStartOf(stepId)!;
        var incoming = IncomingChainEdges(stepId).Single();
        var previous = incoming["source"]!.GetValue<string>();
        var onward = ChainEdge(ExitOf(stepId));
        var next = onward?["target"]!.GetValue<string>();

        List("edges").Remove(incoming);
        if (onward != null)
            List("edges").Remove(onward);

        if (previous == sequenceStart && TypeOf(Node(next)) is "" or FlowEndType or BranchEndType)
        {
            if (TypeOf(Node(sequenceStart)) == TriggerType)
            {
                if (next != null)
                    RemoveNodes([next]);
                AddRootPlaceholder(sequenceStart);
            }
            else if (next != null)
            {
                AddBranchPlaceholder(sequenceStart, next);
            }
        }
        else if (next != null)
        {
            AddEdge(PlusEdge(previous, next));
        }
    }

    /// <summary>The ids of a step and every node that belongs to it.</summary>
    public HashSet<string> Subtree(string stepId)
    {
        var exit = ExitOf(stepId);
        var found = new HashSet<string> { stepId };
        var pending = new Queue<string>([stepId]);

        while (pending.TryDequeue(out var current))
        {
            var inside = current != exit
                ? Edges.Where(edge => edge["source"]!.GetValue<string>() == current && !IsLoopBack(edge))
                    .Select(edge => edge["target"]!.GetValue<string>())
                : [];
            var attached = Edges
                .Where(edge => edge["target"]!.GetValue<string>() == current && IsAttachment(edge))
                .Select(edge => edge["source"]!.GetValue<string>());

            foreach (var id in inside.Concat(attached).ToList())
            {
                if (found.Add(id))
                    pending.Enqueue(id);
            }
        }

        return found;
    }

    public void RemoveNodes(IReadOnlyCollection<string> ids)
    {
        foreach (var edge in Edges.Where(edge => ids.Contains(edge["source"]!.GetValue<string>())
                     || ids.Contains(edge["target"]!.GetValue<string>())).ToList())
        {
            List("edges").Remove(edge);
        }

        foreach (var node in Nodes.Where(node => ids.Contains(Id(node))).ToList())
            List("nodes").Remove(node);
    }

    /// <summary>Gives a new Router its merge node, default branch and one branch per label.</summary>
    public IReadOnlyList<string> AddRouterParts(string routerId, IEnumerable<string> labels)
    {
        var router = Node(routerId)!;
        var merge = NewSupport(MergeType);
        AddNodes(merge);
        Data(router)["mergeBranchesNodeId"] = Id(merge);
        Data(router)["branches"] = new JsonArray();

        var defaultBranch = AddBranch(routerId, "Default", isDefault: true);
        return labels.Select(label => AddBranch(routerId, label, isDefault: false))
            .Append(defaultBranch)
            .ToList();
    }

    /// <summary>Adds an empty branch to a Router, ahead of its default branch.</summary>
    public string AddBranch(string routerId, string label, bool isDefault)
    {
        var router = Data(Node(routerId)!);
        var mergeId = router["mergeBranchesNodeId"]!.GetValue<string>();
        var branch = NewNode(BranchType, new JsonObject
        {
            ["type"] = BranchType,
            ["name"] = isDefault ? "DefaultBranch" : "ConditionalBranchActivity",
            ["label"] = label,
            ["description"] = "Add one or more conditions",
            ["mergeBranchesNodeId"] = mergeId,
        });
        var end = NewBranchEnd("CondtionalBranch", routerId);
        AddNodes(branch, end);

        var entry = SimpleEdge(routerId, Id(branch), routerId);
        AddEdge(entry);
        AddBranchPlaceholder(Id(branch), Id(end));
        AddEdge(CustomEdge(Id(end), mergeId));

        var branches = router["branches"]!.AsArray();
        if (isDefault)
        {
            router["defaultBranchNodeId"] = Id(branch);
            router["conditional2DefaultBranchEdgeId"] = Id(entry);
            branches.Add(Id(branch));
        }
        else
        {
            var defaultAt = branches.Select(item => item!.GetValue<string>()).ToList()
                .IndexOf(router["defaultBranchNodeId"]?.GetValue<string>() ?? "");
            branches.Insert(defaultAt < 0 ? branches.Count : defaultAt, Id(branch));
        }

        return Id(branch);
    }

    /// <summary>Removes a Router branch and the steps inside it.</summary>
    public void RemoveBranch(string routerId, string branchId)
    {
        var ids = new HashSet<string> { branchId };
        var pending = new Queue<string>([branchId]);

        while (pending.TryDequeue(out var current))
        {
            if (TypeOf(Node(current)) == BranchEndType
                && Data(Node(current)!)["customParentId"]?.GetValue<string>() == routerId)
            {
                continue;
            }

            foreach (var edge in Edges.Where(edge => !IsLoopBack(edge)
                         && (edge["source"]!.GetValue<string>() == current
                             || (IsAttachment(edge) && edge["target"]!.GetValue<string>() == current))).ToList())
            {
                var other = edge["source"]!.GetValue<string>() == current
                    ? edge["target"]!.GetValue<string>()
                    : edge["source"]!.GetValue<string>();
                if (ids.Add(other))
                    pending.Enqueue(other);
            }
        }

        var branches = Data(Node(routerId)!)["branches"]!.AsArray();
        branches.Remove(branches.First(item => item!.GetValue<string>() == branchId));
        RemoveNodes(ids);
    }

    /// <summary>Gives a new Loop its empty body and merge node.</summary>
    public string AddLoopParts(string loopId)
    {
        var start = NewSupport(BranchStartType);
        var end = NewBranchEnd("LoopBranch", loopId);
        var merge = NewSupport(MergeType);
        AddNodes(start, end, merge);
        Data(Node(loopId)!)["mergeBranchesNodeId"] = Id(merge);

        AddEdge(CustomEdge(loopId, Id(start)));
        AddBranchPlaceholder(Id(start), Id(end));
        AddEdge(CustomEdge(Id(end), Id(merge)));

        var repeat = NewEdge(Id(merge), loopId);
        repeat["deletable"] = false;
        repeat["type"] = LoopBackType;
        repeat["selectable"] = false;
        repeat["targetHandle"] = "for-loop-repeat";
        repeat["sourceHandle"] = "branch-return";
        repeat["style"] = Style(dashed: true);
        repeat["markerEnd"] = Marker(repeat);
        AddEdge(repeat);

        return Id(start);
    }

    /// <summary>Gives a new AI step the model node Studio draws under it.</summary>
    public void AddModelNode(string stepId)
    {
        var model = NewSupport(ModelType);
        model["parentId"] = stepId;
        model["className"] = "nodrag";
        model["position"] = Position(64, 112);
        AddNodes(model);

        var edge = NewEdge(Id(model), stepId);
        edge["deletable"] = false;
        edge["selectable"] = false;
        edge["style"] = Style(dashed: true);
        edge["targetHandle"] = "model-node";
        AddEdge(edge);
    }

    public static JsonObject NewStep(string type, JsonObject data) => NewNode(type, data);

    /// <summary>Lays the steps out left to right, with branches one below the other.</summary>
    public void Layout()
    {
        var root = Node(RootId)!;
        Place(root, 0, LaneHeight / 2);
        PlaceSequence(Id(root), Size(root).Width + RankGap, LaneHeight / 2);
    }

    private double PlaceSequence(string startId, double x, double centerY)
    {
        RuntimeHelpers.EnsureSufficientExecutionStack();
        var last = startId;
        foreach (var stepId in Sequence(startId))
        {
            x = PlaceStep(stepId, x, centerY) + RankGap;
            last = ExitOf(stepId);
        }

        var tail = ChainEdge(last) is { } edge ? Node(edge["target"]!.GetValue<string>()) : null;
        if (TypeOf(tail) is PlusType or PlusFirstType)
        {
            Place(tail!, x, centerY);
            x += Size(tail!).Width + RankGap;
        }
        else if (TypeOf(tail) == FlowEndType)
        {
            Place(tail!, x, centerY);
        }

        return x;
    }

    private double PlaceStep(string stepId, double x, double centerY)
    {
        var node = Node(stepId)!;
        Place(node, x, centerY);
        var right = x + Size(node).Width;
        var sequences = SequencesOf(stepId);
        if (sequences.Count == 0)
            return right;

        var heights = sequences.Select(Height).ToList();
        var top = centerY - (heights.Sum() + LaneGap * (heights.Count - 1)) / 2;
        var ends = new List<(string Start, double CenterY, double X)>();

        for (var index = 0; index < sequences.Count; index++)
        {
            var lane = top + heights[index] / 2;
            var start = Node(sequences[index])!;
            Place(start, right + RankGap, lane);
            ends.Add((sequences[index], lane,
                PlaceSequence(sequences[index], right + RankGap * 2 + Size(start).Width, lane)));
            top += heights[index] + LaneGap;
        }

        var endX = ends.Max(end => end.X);
        foreach (var (start, lane, _) in ends)
        {
            if (BranchEndOf(start) is { } end)
                Place(end, endX, lane);
        }

        var merge = Node(ExitOf(stepId))!;
        Place(merge, endX + RankGap, centerY);
        return endX + RankGap + Size(merge).Width;
    }

    private JsonObject? BranchEndOf(string startId)
    {
        var steps = Sequence(startId);
        var last = steps.Count > 0 ? ExitOf(steps[^1]) : startId;
        var next = ChainEdge(last) is { } edge ? Node(edge["target"]!.GetValue<string>()) : null;

        if (TypeOf(next) == PlusType)
            next = ChainEdge(Id(next!)) is { } onward ? Node(onward["target"]!.GetValue<string>()) : null;

        return TypeOf(next) == BranchEndType ? next : null;
    }

    private double Height(string startId) =>
        Sequence(startId)
            .Select(stepId =>
            {
                var sequences = SequencesOf(stepId);
                return sequences.Count == 0
                    ? LaneHeight
                    : sequences.Sum(Height) + LaneGap * (sequences.Count - 1);
            })
            .Append(LaneHeight)
            .Max();

    private static (double Width, double Height) Size(JsonObject node) => TypeOf(node) switch
    {
        BranchStartType or BranchEndType => (0, 12),
        MergeType => (0, 16),
        BranchType => (48, 24),
        "aiNode" => (192, 64),
        FlowEndType => (64, 36),
        _ => (64, 64),
    };

    private static void Place(JsonObject node, double x, double centerY)
    {
        // IMPORTANT NOTE: a node with a parent is positioned relative to it, so it moves with the parent.
        if (node["parentId"] != null)
            return;

        node["position"] = Position(x, centerY - Size(node).Height / 2);
        node["sourcePosition"] = "right";
        node["targetPosition"] = "left";
    }

    private JsonArray List(string name) =>
        _canvas[name] as JsonArray ?? (JsonArray)(_canvas[name] = new JsonArray());

    private static bool IsLoopBack(JsonObject edge) => edge["type"]?.GetValue<string>() == LoopBackType;

    private static bool IsAttachment(JsonObject edge) => !IsLoopBack(edge) && edge["targetHandle"] != null;

    // IMPORTANT NOTE: Studio adds these while a group is collapsed; they repeat a connection and are not one.
    private static bool IsTemporary(JsonObject edge) =>
        edge["data"] is JsonObject data && data["isTemporary"]?.ToString() == "true";

    private IEnumerable<JsonObject> ChainEdges(string sourceId) =>
        Edges.Where(edge => edge["source"]!.GetValue<string>() == sourceId
            && !IsTemporary(edge)
            && !IsLoopBack(edge)
            && !IsAttachment(edge));

    private JsonObject? ChainEdge(string sourceId) =>
        ChainEdges(sourceId).ToList() is [var only] ? only : null;

    private IEnumerable<JsonObject> IncomingChainEdges(string targetId) =>
        Edges.Where(edge => edge["target"]!.GetValue<string>() == targetId
            && !IsTemporary(edge)
            && !IsLoopBack(edge)
            && !IsAttachment(edge));

    private void AddEdge(JsonObject edge) => List("edges").Add(edge);

    private void AddRootPlaceholder(string triggerId)
    {
        var plus = NewSupport(PlusFirstType);
        plus.Remove("className");
        plus["position"] = Position(150, 0);
        AddNodes(plus);

        var edge = CustomEdge(triggerId, Id(plus));
        edge["style"] = new JsonObject { ["strokeDasharray"] = "5,5", ["strokeWidth"] = 1.5 };
        edge.Remove("markerEnd");
        AddEdge(edge);
    }

    private void AddBranchPlaceholder(string startId, string endId)
    {
        var plus = NewSupport(PlusType);
        AddNodes(plus);
        AddEdge(DottedEdge(startId, Id(plus)));
        AddEdge(DottedEdge(Id(plus), endId));
    }

    private static JsonObject NewNode(string type, JsonObject data) => new()
    {
        ["id"] = Guid.NewGuid().ToString(),
        ["type"] = type,
        ["dragHandle"] = ".custom-drag-handle",
        ["data"] = data,
        ["position"] = Position(0, 0),
        ["deletable"] = true,
        ["draggable"] = true,
        ["selectable"] = true,
    };

    private static JsonObject NewSupport(string type) => new()
    {
        ["id"] = Guid.NewGuid().ToString(),
        ["type"] = type,
        ["position"] = Position(0, 0),
        ["deletable"] = false,
        ["draggable"] = true,
        ["className"] = "",
        ["selectable"] = false,
        ["hidden"] = false,
    };

    private static JsonObject NewBranchEnd(string groupType, string parentStepId) => new()
    {
        ["id"] = Guid.NewGuid().ToString(),
        ["type"] = BranchEndType,
        ["data"] = new JsonObject { ["groupType"] = groupType, ["customParentId"] = parentStepId },
        ["position"] = Position(0, 0),
        ["deletable"] = false,
        ["draggable"] = true,
        ["selectable"] = false,
    };

    private static JsonObject Position(double x, double y) => new() { ["x"] = x, ["y"] = y };

    private static JsonObject NewEdge(string source, string target) => new()
    {
        ["id"] = Guid.NewGuid().ToString(),
        ["source"] = source,
        ["target"] = target,
    };

    private static JsonObject Style(bool dashed)
    {
        var style = new JsonObject { ["strokeWidth"] = 1 };
        if (dashed)
            style["strokeDasharray"] = "5,5";
        return style;
    }

    private static string Marker(JsonObject edge) => "markerArrow_" + Id(edge);

    private static JsonObject PlusEdge(string source, string target)
    {
        var edge = NewEdge(source, target);
        edge["markerEnd"] = Marker(edge);
        edge["deletable"] = true;
        edge["style"] = Style(dashed: false);
        edge["label"] = "plus";
        return edge;
    }

    private static JsonObject CustomEdge(string source, string target)
    {
        var edge = NewEdge(source, target);
        edge["type"] = "customStepEdge";
        edge["deletable"] = false;
        edge["selectable"] = false;
        edge["style"] = Style(dashed: false);
        edge["markerEnd"] = Marker(edge);
        return edge;
    }

    private static JsonObject DottedEdge(string source, string target)
    {
        var edge = NewEdge(source, target);
        edge["deletable"] = false;
        edge["selectable"] = false;
        edge["style"] = Style(dashed: true);
        return edge;
    }

    private static JsonObject SimpleEdge(string source, string target, string parentId)
    {
        var edge = NewEdge(source, target);
        edge["deletable"] = false;
        edge["selectable"] = false;
        edge["parentId"] = parentId;
        return edge;
    }
}
