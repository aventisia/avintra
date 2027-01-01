namespace WorkspaceAPIs.Helpers;

public sealed partial class AutomationCanvas
{
    /// <summary>A Studio step group as it stood before a change.</summary>
    public sealed record Group(string Id, string HeadId, HashSet<string> Members, HashSet<string> Links, int Steps);

    public List<Group> Groups() =>
        Nodes.Where(node => GroupIdOf(node) != null)
            .GroupBy(node => GroupIdOf(node)!)
            .Select(group =>
            {
                var members = group.Select(Id).ToHashSet();
                var head = group.FirstOrDefault(node => node["data"]!["isGroupHead"]?.ToString() == "true");
                return new Group(group.Key, head == null ? "" : Id(head), members, LinksFrom(members), group.Count(IsStep));
            })
            .ToList();

    /// <summary>
    /// Opens each group whose steps, or the step after it, changed. Steps put between its members join
    /// it, steps moved away leave it, and it ends when its first step is removed or moved.
    /// </summary>
    public void Regroup(IEnumerable<Group> groups, IReadOnlySet<string> moved)
    {
        foreach (var group in groups)
        {
            if (LinksFrom(group.Members).SetEquals(group.Links))
                continue;

            var steps = moved.Contains(group.HeadId) ? [] : GroupSteps(group, moved);
            if (steps.Count == 0)
            {
                Dissolve(group.Id);
                continue;
            }

            var count = Data(Node(group.HeadId)!)["count"]?.GetValue<int>() ?? group.Steps;
            var members = steps.SelectMany(Subtree).Where(id => TypeOf(Node(id)) != ModelType).ToHashSet();

            foreach (var other in members.Select(id => GroupIdOf(Node(id)!)).Distinct().ToList())
            {
                if (other != null && other != group.Id)
                    Dissolve(other);
            }

            Dissolve(group.Id);
            foreach (var node in Nodes.Where(node => members.Contains(Id(node))))
                Data(node)["groupId"] = group.Id;

            var head = Data(Node(group.HeadId)!);
            head["isGroupHead"] = true;
            head["isExpanded"] = true;
            head["count"] = Math.Max(1, count + members.Count(id => IsStep(Node(id))) - group.Steps);
        }
    }

    private List<string> GroupSteps(Group group, IReadOnlySet<string> moved)
    {
        var head = Node(group.HeadId);
        List<string> sequence = TypeOf(head) == TriggerType
            ? [group.HeadId, .. Sequence(group.HeadId)]
            : head != null && SequenceStartOf(group.HeadId) is { } start
                ? Sequence(start).SkipWhile(id => id != group.HeadId).ToList()
                : [];

        var end = 0;
        for (var index = 1; index < sequence.Count; index++)
        {
            var id = sequence[index];
            if (group.Members.Contains(id) && (end == index - 1 || !moved.Contains(id)))
                end = index;
        }

        return sequence.Take(end + 1).ToList();
    }

    private void Dissolve(string groupId)
    {
        foreach (var node in Nodes.Where(node => GroupIdOf(node) == groupId).ToList())
        {
            var data = Data(node);
            foreach (var key in new[] { "groupId", "isGroupHead", "isExpanded", "count" })
                data.Remove(key);
            Show(node);
        }

        foreach (var edge in Edges.Where(edge => IsTemporary(edge) && Id(edge).Contains(groupId)).ToList())
            List("edges").Remove(edge);
    }

    private void Show(JsonObject node)
    {
        node["hidden"] = false;
        foreach (var child in Nodes.Where(child => child["parentId"]?.ToString() == Id(node)))
            child["hidden"] = false;
    }

    private HashSet<string> LinksFrom(HashSet<string> ids) =>
        Edges.Where(edge => !IsTemporary(edge) && ids.Contains(edge["source"]!.GetValue<string>()))
            .Select(edge => $"{edge["source"]}>{edge["target"]}")
            .ToHashSet();

    private static string? GroupIdOf(JsonObject node) => node["data"]?["groupId"]?.ToString();
}
