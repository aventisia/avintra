namespace WorkspaceAPIs.Features.VoiceSessions;

/// <summary>Pure helpers for transcript webhook call mode, safe logging, and llmpipeline request payloads.</summary>
public static class VoiceTranscriptWebhookHelpers
{
    /// <summary>Normalizes a call mode to <c>test</c> or <c>live</c>.</summary>
    public static string NormalizeMode(string? mode) =>
        string.Equals(mode?.Trim(), VoiceHistoryMetadata.ModeTest, StringComparison.OrdinalIgnoreCase)
            ? VoiceHistoryMetadata.ModeTest
            : VoiceHistoryMetadata.ModeLive;

    /// <summary>Returns the environment for the call's worker.</summary>
    public static ConfigureEnvironmentType ResolveEnvType(string? mode) =>
        NormalizeMode(mode) == VoiceHistoryMetadata.ModeLive
            ? ConfigureEnvironmentType.Prod
            : ConfigureEnvironmentType.Dev;

    /// <summary>Returns the llmpipeline environment header value for a call mode.</summary>
    public static string GetEnvironmentHeaderValue(string? mode) =>
        ResolveEnvType(mode) == ConfigureEnvironmentType.Prod ? "prod" : "dev";

    /// <summary>Returns the flow space header value, or null when no space is set.</summary>
    public static string? GetSpaceHeaderValue(Guid? spaceId) =>
        spaceId.HasValue && spaceId.Value != Guid.Empty ? spaceId.Value.ToString() : null;

    /// <summary>Reports whether a signed worker conversation claim matches the route id.</summary>
    public static bool IsWorkerConversationClaimValid(string? workerConversationId, Guid conversationId) =>
        Guid.TryParse(workerConversationId, out var parsed) && parsed == conversationId;

    /// <summary>Builds the deterministic llmpipeline transcript notification request JSON.</summary>
    public static string BuildLlmPipelinePayloadJson(
        string webhookUrl,
        string? webhookSecret,
        DateTimeOffset endedAt,
        Guid flowId,
        string? flowName,
        Guid flowVersionId,
        string? mode,
        Guid conversationId)
    {
        var payload = new
        {
            webhook_url = webhookUrl,
            webhook_secret = webhookSecret,
            ended_at = endedAt.UtcDateTime.ToString("O"),
            agent_identity = new
            {
                id = flowId,
                name = flowName,
                versionId = flowVersionId,
            },
            mode = NormalizeMode(mode),
            idempotency_key = $"voice-transcript-{conversationId}",
        };
        return System.Text.Json.JsonSerializer.Serialize(payload);
    }

    /// <summary>Returns only the host of a webhook URL for safe logging.</summary>
    public static string? GetTargetHost(string? webhookUrl)
    {
        if (string.IsNullOrWhiteSpace(webhookUrl))
            return null;

        return Uri.TryCreate(webhookUrl.Trim(), UriKind.Absolute, out var uri) &&
            (uri.Scheme == Uri.UriSchemeHttp || uri.Scheme == Uri.UriSchemeHttps)
            ? uri.Host
            : null;
    }

    /// <summary>Builds the llmpipeline transcript webhook endpoint for a conversation.</summary>
    public static string BuildWebhookEndpoint(string pipelineApiBaseUrl, Guid conversationId) =>
        $"{pipelineApiBaseUrl}/api/chat/conversations/{conversationId}/transcript-webhook";

    /// <summary>Builds the worker-authenticated llmpipeline transcript webhook request.</summary>
    public static HttpRequestMessage BuildWebhookRequest(
        string endpoint,
        string payloadJson,
        string jwt,
        string? mode,
        Guid? spaceId)
    {
        var request = new HttpRequestMessage(HttpMethod.Post, endpoint)
        {
            Content = new StringContent(payloadJson, Encoding.UTF8, "application/json"),
        };
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", jwt);
        request.Headers.Add("X-Env-Type", GetEnvironmentHeaderValue(mode));
        var spaceHeader = GetSpaceHeaderValue(spaceId);
        if (spaceHeader is not null)
            request.Headers.Add("X-Space-Id", spaceHeader);
        return request;
    }
}
