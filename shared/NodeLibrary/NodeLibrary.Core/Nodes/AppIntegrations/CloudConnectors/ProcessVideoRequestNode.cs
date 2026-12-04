using System.IO;
using NodeLibrary.Helpers;

namespace NodeLibrary.CloudConnectorNodes;

// Internal workflow node for Video AI requests. Submits a video job, polls for
// progress, waits up to the node wait limit, saves the finished clip to
// workspace file storage and passes a file reference to the next node.
public class ProcessVideoRequestNode : BaseNode
{
    private static readonly HttpClient _statusClient = new() { Timeout = TimeSpan.FromSeconds(60) };
    private static readonly HttpClient _contentClient = new() { Timeout = TimeSpan.FromMinutes(12) };

    private const string EmptyPromptMessage = "Enter a prompt first.";

    [DisplayName("Model Configuration")]
    public required InArgument<JsonElement> ModelConfig { get; set; }

    [DisplayName("Prompt")]
    public InArgument<string> Prompt { get; set; } = new InArgument<string>();

    [DisplayName("Start Image")]
    public InArgument<List<string>> StartImage { get; set; } = new InArgument<List<string>>();

    [DisplayName("Video Options")]
    public InArgument<JsonElement> VideoOptions { get; set; } = new InArgument<JsonElement>();

    [DisplayName("Wait limit (minutes)")]
    public InArgument<double> TimeoutMinutes { get; set; } = new InArgument<double>();

    [DisplayName("Result")]
    public OutArgument<JsonElement> Result { get; set; } = new OutArgument<JsonElement>();

    protected override async Task ExecuteAsync(INodeContext context)
    {
        try
        {
            var modelConfig = ModelConfig.Get(context);
            var prompt = Prompt.Get(context);
            if (string.IsNullOrWhiteSpace(prompt))
                throw new ArgumentException(EmptyPromptMessage);
            var startImage = FormatStartImage(StartImage.Get(context));
            var videoOptions = ReadVideoOptions(VideoOptions.Get(context));
            var timeoutMinutes = TimeoutMinutes.Get(context);
            if (timeoutMinutes <= 0) timeoutMinutes = 10;

            var flowMetadata = FlowMetadata.Get(context) ?? throw new InvalidOperationException("Agent metadata is required");
            var callerContext = CallerContext.Get(context) ?? throw new InvalidOperationException("Caller context is required");

            var baseUrl = callerContext.AppBaseUrl ?? throw new InvalidOperationException("App base URL is required");
            var normalizedBaseUrl = baseUrl.StartsWith("http://", StringComparison.OrdinalIgnoreCase) ||
                                    baseUrl.StartsWith("https://", StringComparison.OrdinalIgnoreCase)
                ? baseUrl.TrimEnd('/')
                : $"https://{baseUrl.TrimEnd('/')}";
            var apiBase = $"{normalizedBaseUrl}/llmpipeline/api/v2/llm/videos";

            var startObj = new
            {
                provider = GetStringProperty(modelConfig, "provider"),
                model = GetStringProperty(modelConfig, "model"),
                prompt = prompt ?? "",
                start_image = startImage,
                duration = videoOptions.duration,
                shape = videoOptions.shape,
                quality = videoOptions.quality,
                credential_name = CredentialReferenceHelper.Read(modelConfig),
                ref_type = "Agent",
                ref_id = flowMetadata.Id,
                ref_name = flowMetadata.Name,
                action = "AgentExecution"
            };
            var jobId = await PostJson(apiBase + "/generate", startObj, callerContext, context, "video");
            var deadline = DateTimeOffset.UtcNow.AddMinutes(timeoutMinutes);
            while (true)
            {
                var statusJson = await GetJson($"{apiBase}/{jobId}", callerContext, context, "video", _statusClient);
                var stage = statusJson.TryGetProperty("stage", out var s) ? s.GetString() : "generating";
                if (string.Equals(stage, "completed", StringComparison.OrdinalIgnoreCase)) break;
                if (string.Equals(stage, "failed", StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(stage, "expired", StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(stage, "cancelled", StringComparison.OrdinalIgnoreCase))
                {
                    var err = statusJson.TryGetProperty("error", out var e) ? e.GetString() : "The video request failed.";
                    throw new InvalidOperationException(string.IsNullOrWhiteSpace(err) ? "The video request failed." : err);
                }
                if (DateTimeOffset.UtcNow > deadline)
                    throw new TimeoutException($"The video was not ready within {timeoutMinutes} minutes.");
                await Task.Delay(TimeSpan.FromSeconds(5));
            }
            var contentJson = await GetJson($"{apiBase}/{jobId}/content", callerContext, context, "video", _contentClient);
            var fileUrl = contentJson.TryGetProperty("file_url", out var f) ? f.GetString() : null;
            if (string.IsNullOrWhiteSpace(fileUrl))
                throw new InvalidOperationException("The finished clip could not be collected.");
            var size = ResolveVideoSize(videoOptions.shape, videoOptions.quality);
            var resultObj = new { file_url = fileUrl, mime_type = "video/mp4", provider = GetStringProperty(modelConfig, "provider"), model = GetStringProperty(modelConfig, "model"), seconds = videoOptions.duration, size = size };
            Result.Set(context, JsonSerializer.SerializeToElement(resultObj));
            StatusMessage.Set(context, "Request processed successfully.");
            IsSuccess.Set(context, true);
        }
        catch (Exception ex)
        {
            StatusMessage.Set(context, $"Error: {ex.GetBaseException().Message}");
            IsSuccess.Set(context, false);
        }
    }

    private static async Task<string?> FormatStartImage(List<string>? references)
    {
        if (references == null) return null;
        foreach (var reference in references)
        {
            if (string.IsNullOrWhiteSpace(reference)) continue;
            var value = reference.Trim().Trim('[', ']', '"');
            if (value.StartsWith("data:", StringComparison.OrdinalIgnoreCase))
            {
                if (EstimatedDataUrlBytes(value) > 10L * 1024 * 1024)
                    throw new ArgumentException("You can attach up to 4 reference images with a combined size of 10 MB.");
                if (!IsSupportedDataUrlImage(value))
                    throw new ArgumentException("Only PNG, JPEG and WebP images can be used as reference images.");
                return value;
            }
            if (value.StartsWith("https://", StringComparison.OrdinalIgnoreCase)) return value;
            if (value.StartsWith("http://", StringComparison.OrdinalIgnoreCase) || value.StartsWith("file:", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Only https:// image URLs are accepted as references.");
            if (!File.Exists(value))
                throw new ArgumentException($"Start image '{value}' was not found. Use an existing PNG, JPEG or WebP file, a data URL, or an https:// image URL.");
            var ext = Path.GetExtension(value).ToLowerInvariant();
            var mime = ext switch { ".png" => "image/png", ".jpg" or ".jpeg" => "image/jpeg", ".webp" => "image/webp", _ => null };
            if (mime == null) throw new ArgumentException($"Start image '{value}' must be a PNG, JPEG or WebP file.");
            var bytes = await File.ReadAllBytesAsync(value);
            if (bytes.LongLength > 10L * 1024 * 1024)
                throw new ArgumentException("You can attach up to 4 reference images with a combined size of 10 MB.");
            if (!HasImageMagicBytes(bytes))
                throw new ArgumentException($"Start image '{value}' must be a PNG, JPEG or WebP file.");
            return $"data:{mime};base64,{Convert.ToBase64String(bytes)}";
        }
        return null;
    }

    private static bool HasImageMagicBytes(byte[] bytes)
    {
        if (bytes.Length >= 8 && bytes[0] == 0x89 && bytes[1] == 0x50 && bytes[2] == 0x4E && bytes[3] == 0x47) return true;
        if (bytes.Length >= 3 && bytes[0] == 0xFF && bytes[1] == 0xD8 && bytes[2] == 0xFF) return true;
        if (bytes.Length >= 12 && bytes[0] == 0x52 && bytes[1] == 0x49 && bytes[2] == 0x46 && bytes[3] == 0x46 &&
            bytes[8] == 0x57 && bytes[9] == 0x45 && bytes[10] == 0x42 && bytes[11] == 0x50) return true;
        return false;
    }

    private static bool IsSupportedDataUrlImage(string dataUrl)
    {
        var comma = dataUrl.IndexOf(',');
        if (comma < 0) return false;
        var meta = dataUrl.Substring(0, comma);
        var semi = meta.IndexOf(';');
        var mime = (semi >= 0 ? meta.Substring(5, semi - 5) : meta.Substring(5)).Trim().ToLowerInvariant();
        if (mime == "image/jpg") mime = "image/jpeg";
        if (mime != "image/png" && mime != "image/jpeg" && mime != "image/webp") return false;
        // IMPORTANT NOTE: the mime prefix alone can hide an SVG, so sniff the
        // decoded bytes when they are base64; undecodable payloads fall back to the mime check.
        var payload = dataUrl.Substring(comma + 1).Trim();
        try
        {
            var bytes = Convert.FromBase64String(payload);
            if (bytes.Length == 0) return false;
            return HasImageMagicBytes(bytes);
        }
        catch
        {
            return true;
        }
    }

    private static long EstimatedDataUrlBytes(string dataUrl)
    {
        var comma = dataUrl.IndexOf(',');
        if (comma < 0) return 0;
        return ((long)(dataUrl.Length - comma - 1) * 3) / 4;
    }

    private static (string? duration, string? shape, string? quality) ReadVideoOptions(JsonElement element)
    {
        if (element.ValueKind is JsonValueKind.Undefined or JsonValueKind.Null) return (null, null, null);
        return (GetStringOrNumberProperty(element, "duration"), GetStringProperty(element, "shape"), GetStringProperty(element, "quality"));
    }

    private static string? GetStringOrNumberProperty(JsonElement element, string propertyName)
    {
        if (element.ValueKind is JsonValueKind.Undefined or JsonValueKind.Null) return null;
        if (!element.TryGetProperty(propertyName, out var prop)) return null;
        return prop.ValueKind switch
        {
            JsonValueKind.String => prop.GetString(),
            JsonValueKind.Number => prop.GetRawText(),
            _ => null,
        };
    }

    private static string? ResolveVideoSize(string? shape, string? quality)
    {
        // IMPORTANT NOTE: mirrors videos/options.resolve_size so the runner echoes
        // the same WxH resolution LiteLLM video calls expect.
        var s = shape?.Trim().ToLowerInvariant();
        var q = quality?.Trim().ToLowerInvariant();
        if (!string.IsNullOrEmpty(s) && !string.IsNullOrEmpty(q))
        {
            var hit = (s, q) switch
            {
                ("landscape", "720p") => "1280x720",
                ("landscape", "1080p") => "1920x1080",
                ("portrait", "720p") => "720x1280",
                ("portrait", "1080p") => "1080x1920",
                _ => null,
            };
            if (hit != null) return hit;
        }
        if (s == "landscape") return "1280x720";
        if (s == "portrait") return "720x1280";
        if (q == "720p") return "1280x720";
        if (q == "1080p") return "1920x1080";
        return null;
    }

    private async Task<string> PostJson(string url, object payload, CallerContext caller, INodeContext context, string noun)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, url);
        request.Headers.Accept.Add(new System.Net.Http.Headers.MediaTypeWithQualityHeaderValue("application/json"));
        request.Headers.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", caller.AccessToken);
        NodeHttpHeaders.ApplyEnvHeader(request, caller);
        request.Content = new StringContent(JsonSerializer.Serialize(payload), System.Text.Encoding.UTF8, "application/json");
        var response = await _contentClient.SendAsync(request);
        var body = await response.Content.ReadAsStringAsync();
        if (!response.IsSuccessStatusCode) throw new InvalidOperationException(ReadableApiErrorHelper.ReadableApiError(body, (int)response.StatusCode, noun));
        using var doc = JsonDocument.Parse(body);
        return doc.RootElement.TryGetProperty("job_id", out var id) ? id.GetString() ?? "" : "";
    }

    private async Task<JsonElement> GetJson(string url, CallerContext caller, INodeContext context, string noun, HttpClient? client = null)
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, url);
        request.Headers.Accept.Add(new System.Net.Http.Headers.MediaTypeWithQualityHeaderValue("application/json"));
        request.Headers.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", caller.AccessToken);
        NodeHttpHeaders.ApplyEnvHeader(request, caller);
        var response = await (client ?? _statusClient).SendAsync(request);
        var body = await response.Content.ReadAsStringAsync();
        if (!response.IsSuccessStatusCode) throw new InvalidOperationException(ReadableApiErrorHelper.ReadableApiError(body, (int)response.StatusCode, noun));
        return JsonDocument.Parse(body).RootElement.Clone();
    }

    private static string? GetStringProperty(JsonElement element, string propertyName)
    {
        if (element.ValueKind is JsonValueKind.Undefined or JsonValueKind.Null) return null;
        return element.TryGetProperty(propertyName, out var prop) ? prop.GetString() : null;
    }
}
