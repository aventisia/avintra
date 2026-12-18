using System.Net;
using Microsoft.Extensions.Caching.Memory;

namespace WorkspaceAPIs.Services;

public partial class ChatArtifactsService
{
    private const string LlmPipelineClientName = "LLMPipeline";
    private const string SlidePreviewsPath = "api/slide-previews";
    private const string PptxContentType = "application/vnd.openxmlformats-officedocument.presentationml.presentation";
    private static readonly TimeSpan ContentHashLifetime = TimeSpan.FromHours(1);

    public async Task<ServiceResponse<ChatArtifactSlidesDto>> GetChatArtifactSlidesAsync(Guid chatArtifactId, string accessToken)
    {
        var serviceResponse = ServiceResponse<ChatArtifactSlidesDto>.Create("Failed to prepare slides", 500);

        try
        {
            var artifact = await FindOwnedDeckAsync(chatArtifactId);
            var deck = artifact is null ? null : await ReadDeckAsync(artifact);
            if (deck is null)
            {
                _logger.LogWarning("Slide preview skipped for chat artifact {chatArtifactId}: not an owned .pptx within the size limit.", chatArtifactId);
                return serviceResponse.Update("Slides not available", 404);
            }

            var prepared = await PrepareSlidesAsync(chatArtifactId, deck, accessToken);
            return prepared is null
                ? serviceResponse.Update("Slides not available", 404)
                : serviceResponse.Update(null, 200, new ChatArtifactSlidesDto { SlideCount = prepared.SlideCount });
        }
        catch (Exception ex)
        {
            _logger.LogWarning(ex, "Error preparing slides for chat artifact {chatArtifactId}.", chatArtifactId);
            return serviceResponse.Update("Slides not available", 404);
        }
    }

    public async Task<ServiceResponse<byte[]>> GetChatArtifactSlideAsync(Guid chatArtifactId, int number, string accessToken)
    {
        var serviceResponse = ServiceResponse<byte[]>.Create("Failed to fetch slide", 500);

        try
        {
            var artifact = await FindOwnedDeckAsync(chatArtifactId);
            if (artifact is null)
                return serviceResponse.Update("Slide not available", 404);

            var picture = _memoryCache.TryGetValue(ContentHashKey(chatArtifactId), out string? contentHash)
                ? await FetchSlideAsync(contentHash!, number, accessToken)
                : null;
            if (picture is null)
            {
                var deck = await ReadDeckAsync(artifact);
                var prepared = deck is null ? null : await PrepareSlidesAsync(chatArtifactId, deck, accessToken);
                picture = prepared is null || number > prepared.SlideCount
                    ? null
                    : await FetchSlideAsync(prepared.ContentHash, number, accessToken);
            }

            return picture is null
                ? serviceResponse.Update("Slide not available", 404)
                : serviceResponse.Update(null, 200, picture);
        }
        catch (Exception ex)
        {
            _logger.LogWarning(ex, "Error fetching slide {number} of chat artifact {chatArtifactId}.", number, chatArtifactId);
            return serviceResponse.Update("Slide not available", 404);
        }
    }

    private static string ContentHashKey(Guid chatArtifactId) => $"chat-artifact-content-hash:{chatArtifactId}";

    private async Task<OwnedDeck?> FindOwnedDeckAsync(Guid chatArtifactId)
    {
        var artifact = await _unitOfWork.ChatArtifactRepo
            .GetByConditionAsync(w => w.Id == chatArtifactId && w.Conversation.UserId == _userId)
            .AsNoTracking()
            .Select(a => new OwnedDeck(a.BlobPath, a.ContentType, a.SizeBytes))
            .SingleOrDefaultAsync();

        return artifact is not null
            && artifact.ContentType.Equals(PptxContentType, StringComparison.OrdinalIgnoreCase)
            && artifact.SizeBytes is > 0 and <= ChatArtifactsHelpers.MaxFileBytes
            ? artifact
            : null;
    }

    private async Task<byte[]?> ReadDeckAsync(OwnedDeck artifact)
    {
        var dataUrl = artifact.BlobPath.StartsWith(ChatArtifactsHelpers.BlobPrefix, StringComparison.Ordinal)
            ? await ReadBlobAsDataUrlAsync(artifact.BlobPath, artifact.ContentType)
            : artifact.BlobPath;
        var comma = dataUrl.IndexOf(',');
        if (comma < 0 || !dataUrl[..comma].EndsWith(";base64", StringComparison.OrdinalIgnoreCase))
            return null;

        var bytes = Convert.FromBase64String(dataUrl[(comma + 1)..]);
        return bytes.Length > 0 && bytes.Length <= ChatArtifactsHelpers.MaxFileBytes ? bytes : null;
    }

    private async Task<PreparedSlides?> PrepareSlidesAsync(Guid chatArtifactId, byte[] deck, string accessToken)
    {
        using var request = NewLlmPipelineRequest(HttpMethod.Post, SlidePreviewsPath, accessToken);
        request.Content = new ByteArrayContent(deck);
        request.Content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");

        using var response = await _httpClientFactory.CreateClient(LlmPipelineClientName).SendAsync(request);
        if (!response.IsSuccessStatusCode)
        {
            _logger.LogWarning("LLMPipeline answered {statusCode} to a slide preview request at {requestUri}.", (int)response.StatusCode, response.RequestMessage?.RequestUri);
            return null;
        }

        var prepared = System.Text.Json.JsonSerializer.Deserialize<PreparedSlides>(
            await response.Content.ReadAsStringAsync(),
            new JsonSerializerOptions { PropertyNameCaseInsensitive = true });
        if (prepared is not null)
            _memoryCache.Set(ContentHashKey(chatArtifactId), prepared.ContentHash, ContentHashLifetime);
        return prepared;
    }

    private async Task<byte[]?> FetchSlideAsync(string contentHash, int number, string accessToken)
    {
        using var request = NewLlmPipelineRequest(HttpMethod.Get, $"{SlidePreviewsPath}/{contentHash}/{number}", accessToken);
        using var response = await _httpClientFactory.CreateClient(LlmPipelineClientName).SendAsync(request);
        if (response.StatusCode == HttpStatusCode.NotFound)
            return null;

        response.EnsureSuccessStatusCode();
        return await response.Content.ReadAsByteArrayAsync();
    }

    private static HttpRequestMessage NewLlmPipelineRequest(HttpMethod method, string path, string accessToken)
    {
        var request = new HttpRequestMessage(method, path);
        if (!string.IsNullOrWhiteSpace(accessToken))
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken.Trim());
        return request;
    }

    private sealed record OwnedDeck(string BlobPath, string ContentType, long SizeBytes);

    private sealed record PreparedSlides(string ContentHash, int SlideCount);
}
