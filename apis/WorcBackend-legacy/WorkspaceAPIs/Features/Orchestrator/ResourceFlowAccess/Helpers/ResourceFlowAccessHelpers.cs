using ExecutorLibrary.Helpers;
using ExecutorLibrary.Models;
using WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;
using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Helpers;

public static class ResourceFlowAccessHelpers
{
    private const string ToolsReferenceKey = "tools";
    private const string QueuesReferenceKey = "queues";
    private const string SkillsReferenceKey = "skills";
    private const string ConfigStoresReferenceKey = "configStores";
    private const string KnowledgeBasesReferenceKey = "knowledgeBases";
    private const string CredentialsReferenceKey = "credentials";
    // IMPORTANT NOTE: the built-in "Run Python" agent action is no stored tool; LLM Pipeline never loads one for this name.
    public const string RunPythonToolEntry = "builtin.run_python";

    /// <summary>
    /// Matches flows the user owns or can edit, including direct Owner/Can edit shares and legacy Studio Owner/Edit membership.
    /// </summary>
    public static Expression<Func<Flow, bool>> IsOwnedOrEditableBy(IUnitOfWork unitOfWork, Guid userId, Guid tenantId)
    {
        var sharedFlowIds = unitOfWork.ResourceUserAccessRepo
            .GetByConditionAsync(w =>
                w.UserId == userId &&
                w.TenantId == tenantId &&
                w.ResourceType == ResourceTypeEnum.Flow &&
                (w.AccessLevel == ResourceAccessTypeEnum.Owner || w.AccessLevel == ResourceAccessTypeEnum.Edit))
            .Select(w => w.ResourceId);

        return w => w.CreatedByUserId == userId ||
            sharedFlowIds.Contains(w.Id) ||
            (w.FlowUsers != null && w.FlowUsers.Any(a =>
                a.UserId == userId &&
                (a.Type == ProjectUserAccessEnum.Owner || a.Type == ProjectUserAccessEnum.Edit)));
    }

    /// <summary>
    /// Collects the resource names a flow graph references, keyed by resource type.
    /// All supported types are always present; unreferenced types hold an empty list.
    /// </summary>
    public static Dictionary<string, List<string>> CollectReferencedResourceNames(ReactFlowDataModel? flow)
    {
        var references = new Dictionary<string, List<string>>
        {
            [CredentialsReferenceKey] = new(),
            [QueuesReferenceKey] = new(),
            [KnowledgeBasesReferenceKey] = new(),
            [ToolsReferenceKey] = new(),
            [SkillsReferenceKey] = new(),
            [ConfigStoresReferenceKey] = new(),
        };

        if (flow?.Nodes is null)
        {
            return references;
        }

        foreach (var node in flow.Nodes)
        {
            if (node?.Data?.Inputs is null)
            {
                continue;
            }

            var configObj = new JsonObject();
            foreach (var input in node.Data.Inputs)
            {
                if (string.IsNullOrWhiteSpace(input.Key) || IsEmptyInputValue(input.Value))
                {
                    continue;
                }
                configObj[input.Key] = input.Value is JsonElement je
                    ? JsonNode.Parse(je.GetRawText())
                    : JsonNode.Parse(System.Text.Json.JsonSerializer.Serialize(input.Value));
            }

            foreach (Match match in Regex.Matches(configObj.ToJsonString(), @"\{\{__config__([^}]+)\}\}", RegexOptions.IgnoreCase))
            {
                AddIfNotPresent(references[ConfigStoresReferenceKey], match.Groups[1].Value.Trim());
            }

            foreach (var kvp in configObj)
            {
                if (kvp.Key.Contains("__CredentialName__") && kvp.Value is not null)
                {
                    AddIfNotPresent(references[CredentialsReferenceKey], kvp.Value.ToString());
                }
            }

            foreach (var kvp in configObj)
            {
                if (!kvp.Key.Contains("__ModelConfig__") || kvp.Value is not JsonObject mc)
                {
                    continue;
                }
                var credId = CredentialReferenceUtil.Resolve(mc);
                if (credId is not null)
                {
                    AddIfNotPresent(references[CredentialsReferenceKey], credId);
                }
            }

            foreach (var kvp in configObj)
            {
                if (!IsToolsConfigKey(kvp.Key))
                {
                    continue;
                }
                if (IsUnresolvedToolsConfigValue(kvp.Value))
                {
                    throw new FlowValidationException(
                        $"Tools config '{kvp.Key}' cannot use dynamic template values during flow validation.");
                }
                if (!TryGetToolsArray(kvp.Value, out var toolsArr) || toolsArr is null)
                {
                    continue;
                }
                foreach (var item in toolsArr)
                {
                    if (item is not JsonObject toolObj)
                    {
                        continue;
                    }
                    if (toolObj.TryGetPropertyValue("tool", out var toolNode) && toolNode is not null
                        && toolNode.ToString() != RunPythonToolEntry)
                    {
                        var configuredToolName = toolNode.ToString();
                        if (QueuesToolHelpers.IsQueuesToolName(configuredToolName))
                        {
                            continue;
                        }

                        if (!M365AgentToolHelpers.IsAgentToolName(configuredToolName))
                        {
                            AddIfNotPresent(references[ToolsReferenceKey], configuredToolName);
                        }
                    }
                    var toolCred = CredentialReferenceUtil.Resolve(toolObj);
                    if (toolCred is not null)
                    {
                        AddIfNotPresent(references[CredentialsReferenceKey], toolCred);
                    }
                }
            }

            foreach (var kvp in configObj)
            {
                if (!kvp.Key.Contains("__KbConfig__") || kvp.Value is not JsonObject kb)
                {
                    continue;
                }
                if (kb.TryGetPropertyValue("knowledgeBase", out var kbNode) && kbNode is JsonArray kbArr)
                {
                    foreach (var name in kbArr.Where(x => x is not null))
                    {
                        AddIfNotPresent(references[KnowledgeBasesReferenceKey], name!.ToString());
                    }
                }
            }

            foreach (var kvp in configObj)
            {
                if (!kvp.Key.Contains("__SkillsConfig__") || kvp.Value is not JsonObject sc)
                {
                    continue;
                }
                if (sc.TryGetPropertyValue("skills", out var skillsNode) && skillsNode is JsonArray skillsArr)
                {
                    foreach (var name in skillsArr.Where(x => x is not null))
                    {
                        AddIfNotPresent(references[SkillsReferenceKey], name!.ToString());
                    }
                }
            }

            foreach (var kvp in configObj)
            {
                if (kvp.Key.Equals("QueueName", StringComparison.OrdinalIgnoreCase) && kvp.Value is not null)
                {
                    AddIfNotPresent(references[QueuesReferenceKey], kvp.Value.ToString());
                }
            }
        }

        return references;
    }

    /// <summary>
    /// Returns the Avintra Queues actions configured on any node's tools config.
    /// </summary>
    public static HashSet<string> GetQueuesToolActions(ReactFlowDataModel? flow)
    {
        var actions = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var node in flow?.Nodes ?? [])
        {
            if (node?.Data?.Inputs is null)
            {
                continue;
            }

            foreach (var input in node.Data.Inputs)
            {
                if (!IsToolsConfigKey(input.Key) ||
                    IsEmptyInputValue(input.Value) ||
                    !TryGetToolsArray(System.Text.Json.JsonSerializer.SerializeToNode(input.Value), out var tools) ||
                    tools is null)
                {
                    continue;
                }

                actions.UnionWith(tools
                    .OfType<JsonObject>()
                    .Where(tool => QueuesToolHelpers.IsQueuesToolName(tool["tool"]?.ToString()))
                    .SelectMany(tool => (tool["actions"] as JsonArray)?.OfType<JsonObject>() ?? [])
                    .Select(action => action["action"]?.ToString() ?? string.Empty)
                    .Where(action => action.Length > 0));
            }
        }

        return actions;
    }

    public static bool UsesQueuesTool(ReactFlowDataModel? flow)
        => GetQueuesToolActions(flow).Count > 0;

    public static bool IsToolsConfigKey(string key)
        => key.Contains("__ToolsConfig__", StringComparison.Ordinal)
           || key.Equals("ToolsConfig", StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// Mirrors the runtime's empty-input skip so validation does not let a later
    /// empty duplicate hide an earlier applied ToolsConfig value.
    /// </summary>
    public static bool IsEmptyInputValue(object? value)
    {
        if (value is null)
        {
            return true;
        }
        if (value is JsonElement element)
        {
            return element.ValueKind is JsonValueKind.Null or JsonValueKind.Undefined
                || (element.ValueKind == JsonValueKind.String
                    && string.IsNullOrEmpty(element.GetString()));
        }
        return string.IsNullOrEmpty(value.ToString());
    }

    public static bool IsUnresolvedToolsConfigValue(JsonNode? value)
        => value is JsonValue jsonValue
           && jsonValue.TryGetValue<string>(out var text)
           && text.Contains("{{", StringComparison.Ordinal)
           && text.Contains("}}", StringComparison.Ordinal);

    /// <summary>
    /// Mirrors the runtime conversion of the ToolsConfig argument: accepts a JSON array
    /// or a JSON string that deserializes to one.
    /// </summary>
    public static bool TryGetToolsArray(JsonNode? value, out JsonArray? tools)
    {
        tools = null;
        if (value is JsonArray direct)
        {
            tools = direct;
            return true;
        }

        if (value is not JsonValue jsonValue || !jsonValue.TryGetValue<string>(out var raw))
        {
            return false;
        }

        var trimmed = raw.Trim();
        if (!trimmed.StartsWith("[", StringComparison.Ordinal))
        {
            return false;
        }

        try
        {
            if (JsonNode.Parse(trimmed) is JsonArray parsed)
            {
                tools = parsed;
                return true;
            }
        }
        catch (System.Text.Json.JsonException)
        {
        }

        return false;
    }

    /// <summary>
    /// Reads the flow version identifier a called-agent or block node reference points at.
    /// </summary>
    public static bool TryExtractFlowVersionId(JsonElement? reference, out Guid flowVersionId)
    {
        flowVersionId = Guid.Empty;
        if (reference is null)
        {
            return false;
        }

        string? value = reference.Value.ValueKind switch
        {
            JsonValueKind.Object => reference.Value.TryGetProperty("id", out var idProperty) ? idProperty.GetString() : null,
            JsonValueKind.String => reference.Value.GetString(),
            _ => null,
        };

        return Guid.TryParse(value?.Trim(), out flowVersionId);
    }

    /// <summary>
    /// Collects callable sub-flow version ids from enabled call-agent and block nodes.
    /// </summary>
    public static List<Guid> CollectExecutableSubFlowVersionIds(ReactFlowDataModel? flow)
    {
        var versionIds = new HashSet<Guid>();
        if (flow?.Nodes is null)
        {
            return [];
        }

        foreach (var node in flow.Nodes)
        {
            if (node?.Data?.IsDisabled == true)
            {
                continue;
            }

            var reference = string.Equals(node.Type, "callAgentNode", StringComparison.OrdinalIgnoreCase)
                ? node.Data?.SelectedAgent ?? node.Data?.SelectedBlock
                : string.Equals(node.Type, "blockNode", StringComparison.OrdinalIgnoreCase)
                    ? node.Data?.SelectedBlock ?? node.Data?.SelectedAgent
                    : null;

            if (TryExtractFlowVersionId(reference, out var flowVersionId) && flowVersionId != Guid.Empty)
            {
                versionIds.Add(flowVersionId);
            }
        }

        return versionIds.ToList();
    }

    /// <summary>
    /// Returns the user ids that may have chosen references in a flow or flow version.
    /// </summary>
    public static HashSet<Guid> GetFlowAuthorizingUserIds(FlowVersion? version)
    {
        var userIds = new HashSet<Guid>();
        if (version is null)
        {
            return userIds;
        }

        AddIfNotEmpty(userIds, version.CreatedByUserId);
        AddIfNotEmpty(userIds, version.LastModifiedByUserId);
        if (version.Flow is not null)
        {
            AddIfNotEmpty(userIds, version.Flow.CreatedByUserId);
            AddIfNotEmpty(userIds, version.Flow.LastModifiedByUserId);
        }

        return userIds;
    }

    /// <summary>
    /// Resolves referenced flow versions that are neither archived nor inaccessible to any of the authorizing users.
    /// </summary>
    public static async Task<List<FlowVersion>> GetAccessibleSubFlowVersionsAsync(
        IUnitOfWork unitOfWork,
        Guid tenantId,
        IEnumerable<Guid> authorizingUserIds,
        IEnumerable<Guid> flowVersionIds)
    {
        var versionIdList = flowVersionIds.Where(id => id != Guid.Empty).Distinct().ToList();
        if (versionIdList.Count == 0)
        {
            return [];
        }

        var versions = await unitOfWork.FlowVersionRepo
            .GetByConditionAsync(w => versionIdList.Contains(w.Id) && w.TenantId == tenantId)
            .IgnoreQueryFilters()
            .Include(w => w.Flow)
            .AsNoTracking()
            .ToListAsync();

        var candidates = versions
            .Where(w => !w.IsArchived && w.Flow is not null && w.Flow.TenantId == tenantId)
            .ToList();
        if (candidates.Count == 0)
        {
            return [];
        }

        var userIds = authorizingUserIds.Where(id => id != Guid.Empty).Distinct().ToList();
        var versionIds = candidates.Select(w => w.Id).ToList();
        var flowIds = candidates.Select(w => w.FlowId).Distinct().ToList();
        var shares = await unitOfWork.ResourceUserAccessRepo
            .GetByConditionAsync(w =>
                userIds.Contains(w.UserId) &&
                (w.TenantId == tenantId || w.TenantId == Guid.Empty) &&
                ((w.ResourceType == ResourceTypeEnum.FlowVersion && versionIds.Contains(w.ResourceId)) ||
                 (w.ResourceType == ResourceTypeEnum.Flow && flowIds.Contains(w.ResourceId))))
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(w => new { w.UserId, w.ResourceId, w.ResourceType, w.AccessLevel })
            .ToListAsync();

        var allowedLevels = new[]
        {
            ResourceAccessTypeEnum.Owner,
            ResourceAccessTypeEnum.Edit,
            ResourceAccessTypeEnum.View
        };

        return candidates
            .Where(version =>
            {
                var parentFlow = version.Flow!;
                if (version.IsPublished)
                {
                    if (version.IsTenantWideAccess || userIds.Contains(version.CreatedByUserId))
                    {
                        return true;
                    }

                    return shares.Any(share =>
                        share.ResourceType == ResourceTypeEnum.FlowVersion &&
                        share.ResourceId == version.Id &&
                        allowedLevels.Contains(share.AccessLevel));
                }

                if (parentFlow.IsTenantWideAccess || userIds.Contains(parentFlow.CreatedByUserId))
                {
                    return true;
                }

                return shares.Any(share =>
                    share.ResourceType == ResourceTypeEnum.Flow &&
                    share.ResourceId == parentFlow.Id &&
                    allowedLevels.Contains(share.AccessLevel));
            })
            .OrderBy(w => w.CreatedOn)
            .ThenBy(w => w.Id)
            .ToList();
    }

    /// <summary>
    /// Walks enabled sub-flow references from a root version, keeping only accessible versions and guarding cycles.
    /// </summary>
    public static async Task<List<FlowVersion>> CollectAccessibleSubFlowVersionsAsync(
        IUnitOfWork unitOfWork,
        Guid tenantId,
        FlowVersion rootVersion,
        ReactFlowDataModel? rootGraph)
    {
        var result = new List<FlowVersion>();
        var visitedVersionIds = new HashSet<Guid> { rootVersion.Id };
        var authorizers = GetFlowAuthorizingUserIds(rootVersion);
        var pendingGraphs = new Queue<(ReactFlowDataModel Graph, HashSet<Guid> Authorizers)>();
        pendingGraphs.Enqueue((rootGraph ?? new ReactFlowDataModel(), authorizers));

        while (pendingGraphs.Count > 0)
        {
            var (graph, currentAuthorizers) = pendingGraphs.Dequeue();
            var candidateIds = CollectExecutableSubFlowVersionIds(graph)
                .Where(id => !visitedVersionIds.Contains(id))
                .ToList();
            if (candidateIds.Count == 0)
            {
                continue;
            }

            var versions = await GetAccessibleSubFlowVersionsAsync(unitOfWork, tenantId, currentAuthorizers, candidateIds);
            foreach (var version in versions)
            {
                if (!visitedVersionIds.Add(version.Id))
                {
                    continue;
                }

                result.Add(version);
                var nextAuthorizers = new HashSet<Guid>(currentAuthorizers);
                nextAuthorizers.UnionWith(GetFlowAuthorizingUserIds(version));
                pendingGraphs.Enqueue((ReactFlowHelper.Parse(version.ReactFlowObject) ?? new ReactFlowDataModel(), nextAuthorizers));
            }
        }

        return result;
    }

    private static void AddIfNotEmpty(HashSet<Guid> ids, Guid id)
    {
        if (id != Guid.Empty)
        {
            ids.Add(id);
        }
    }

    /// <summary>
    /// Reads the referenced tool names stored in the publish snapshot. Returns null when the snapshot is not valid JSON.
    /// </summary>
    public static List<string>? TryReadReferencedToolNames(string? resourceReferences)
    {
        return TryReadReferencedNames(resourceReferences, ToolsReferenceKey);
    }

    /// <summary>
    /// Reads the referenced queue names stored in the publish snapshot. Returns null when the snapshot is not valid JSON.
    /// </summary>
    public static List<string>? TryReadReferencedQueueNames(string? resourceReferences)
    {
        return TryReadReferencedNames(resourceReferences, QueuesReferenceKey);
    }

    /// <summary>
    /// Reads the referenced skill names stored in the publish snapshot. Returns null when the snapshot is not valid JSON.
    /// </summary>
    public static List<string>? TryReadReferencedSkillNames(string? resourceReferences)
    {
        return TryReadReferencedNames(resourceReferences, SkillsReferenceKey);
    }

    /// <summary>
    /// Reads the referenced config store names stored in the publish snapshot. Returns null when the snapshot is not valid JSON.
    /// </summary>
    public static List<string>? TryReadReferencedConfigStoreNames(string? resourceReferences)
    {
        return TryReadReferencedNames(resourceReferences, ConfigStoresReferenceKey);
    }

    /// <summary>
    /// Picks the resource a publish resolves a name to: current space, then Central, then other spaces, oldest first.
    /// </summary>
    public static T? PickResolved<T>(IEnumerable<T> candidates, Guid? targetSpaceId, Func<T, Guid?> spaceSelector, Func<T, DateTimeOffset> createdOnSelector, Func<T, Guid> idSelector)
    {
        return candidates
            .OrderBy(w => spaceSelector(w) == targetSpaceId ? 0 : (spaceSelector(w) == null ? 1 : 2))
            .ThenBy(w => createdOnSelector(w))
            .ThenBy(w => idSelector(w))
            .FirstOrDefault();
    }

    /// <summary>
    /// Reads the referenced knowledge base names stored in the publish snapshot. Returns null when the snapshot is not valid JSON.
    /// </summary>
    public static List<string>? TryReadReferencedKnowledgeBaseNames(string? resourceReferences)
    {
        return TryReadReferencedNames(resourceReferences, KnowledgeBasesReferenceKey);
    }

    /// <summary>
    /// Picks the tool a publish resolves a name to: current space, then Central, then other spaces, oldest first.
    /// </summary>
    public static Tool? PickResolvedTool(IEnumerable<Tool> candidates, Guid? targetSpaceId)
    {
        return PickResolved(candidates, targetSpaceId, w => w.SpaceId, w => w.CreatedOn, w => w.Id);
    }

    /// <summary>
    /// Picks the queue a publish resolves a name to: current space, then Central, then other spaces, oldest first.
    /// </summary>
    public static Queue? PickResolvedQueue(IEnumerable<Queue> candidates, Guid? targetSpaceId)
    {
        return PickResolved(candidates, targetSpaceId, w => w.SpaceId, w => w.CreatedOn, w => w.Id);
    }

    /// <summary>
    /// Picks the knowledge base a publish resolves a name to: current space, then Central, then other spaces, oldest first.
    /// </summary>
    public static KnowledgeBase? PickResolvedKnowledgeBase(IEnumerable<KnowledgeBase> candidates, Guid? targetSpaceId)
    {
        return PickResolved(candidates, targetSpaceId, w => w.SpaceId, w => w.CreatedOn, w => w.Id);
    }

    /// <summary>
    /// Picks the config store a publish resolves a name to: current space, then Central, then other spaces, oldest first.
    /// </summary>
    public static ConfigStore? PickResolvedConfigStore(IEnumerable<ConfigStore> candidates, Guid? targetSpaceId)
    {
        return PickResolved(candidates, targetSpaceId, w => w.SpaceId, w => w.CreatedOn, w => w.Id);
    }

    /// <summary>
    /// Picks the skill a publish resolves a name to: current space, then Central, then other spaces, oldest first.
    /// </summary>
    public static Skill? PickResolvedSkill(IEnumerable<Skill> candidates, Guid? targetSpaceId)
    {
        return PickResolved(candidates, targetSpaceId, w => w.SpaceId, w => w.CreatedOn, w => w.Id);
    }

    /// <summary>
    /// Reads the referenced credential names stored in the publish snapshot. Returns null when the snapshot is not valid JSON.
    /// </summary>
    public static List<string>? TryReadReferencedCredentialNames(string? resourceReferences)
    {
        return TryReadReferencedNames(resourceReferences, CredentialsReferenceKey);
    }

    /// <summary>
    /// Picks the credential a publish resolves a name to: current space, then Central, then other spaces, oldest first.
    /// </summary>
    public static VaultCredential? PickResolvedCredential(IEnumerable<VaultCredential> candidates, Guid? targetSpaceId)
    {
        return PickResolved(candidates, targetSpaceId, w => w.SpaceId, w => w.CreatedOn, w => w.Id);
    }

    /// <summary>
    /// Combines a count with its singular noun, pluralizing when needed.
    /// </summary>
    public static string Pluralize(int count, string singular)
    {
        return $"{count} {singular}{(count == 1 ? string.Empty : "s")}";
    }

    private static List<string>? TryReadReferencedNames(string? resourceReferences, string referenceKey)
    {
        if (string.IsNullOrWhiteSpace(resourceReferences))
        {
            return new List<string>();
        }

        try
        {
            var references = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, List<string>>>(resourceReferences);
            return references != null && references.TryGetValue(referenceKey, out var names) && names != null
                ? names
                : new List<string>();
        }
        catch (System.Text.Json.JsonException)
        {
            return null;
        }
    }

    private static void AddIfNotPresent(List<string> list, string? value)
    {
        if (string.IsNullOrWhiteSpace(value)) return;
        if (!list.Contains(value, StringComparer.OrdinalIgnoreCase))
        {
            list.Add(value);
        }
    }
}
