using WorkspaceAPIs.Features.Chats.StreamingChat.DTOs;

namespace WorkspaceAPIs.Features.Chats.StreamingChat.Service;

public partial class StreamingChatService
{
    /// <summary>
    /// Streams the turn a Create click starts: the pipeline builds the clicked Blueprint and nothing else.
    /// The caller has already checked that the conversation is the user's own, agent-less and not archived.
    /// </summary>
    private async IAsyncEnumerable<string> StreamAutomationBuildAsync(
        StreamingChatRequestDto request,
        LlmModelSelection selection,
        [System.Runtime.CompilerServices.EnumeratorCancellation] CancellationToken cancellationToken)
    {
        var refusal = AutomationBuildRules.Refusal(
            _environmentConfig.IsCommunityDeployment,
            _httpContextAccessor.HttpContext?.User.IsInRole(CustomRolesEnum.TD.ToString()) == true);
        if (refusal is null && (request.IsTempChat || request.ConversationId is null))
            refusal = "Create works only in a saved chat.";
        if (refusal is null && !AutomationBuildRules.AllowsModel(selection.Provider, selection.Model))
        {
            refusal = $"Creating works with {string.Join(" or ", AutomationBuildRules.Models.Select(m => m.Name))}. "
                + "Switch the model and try again.";
        }

        var buildKey = refusal is null
            ? AutomationBuildRules.BuildKey(request.ConversationId!.Value, request.BuildBlueprint!)
            : null;
        if (buildKey is null)
        {
            yield return SerializeError(refusal ?? "That plan can't be read. Ask for the Blueprint again.");
            yield break;
        }

        var payload = new
        {
            provider = selection.Provider,
            model = selection.Model,
            credential_name = selection.CredentialName,
            input = new[] { new { role = "user", content = request.UserInput } },
            stream = true,
            conversation_id = request.ConversationId.ToString(),
            keep_user_turns = request.KeepUserTurns,
            ref_type = "Platform",
            ref_id = request.ConversationId.ToString(),
            ref_name = "Agent building",
            action = nameof(ActionTypesEnum.AgentBuilding),
            build_key = buildKey,
            build_blueprint = request.BuildBlueprint,
        };
        var spaceId = _currentTenantService.CurrentSpaceId;
        await foreach (var chunk in RelayPipelineStreamAsync(
            "/api/chat/completions/normalized",
            payload,
            spaceId == Guid.Empty ? null : spaceId,
            _currentTenantService.CurrentEnvType == ConfigureEnvironmentType.Prod ? "prod" : "dev",
            cancellationToken))
        {
            yield return chunk;
        }
    }
}
