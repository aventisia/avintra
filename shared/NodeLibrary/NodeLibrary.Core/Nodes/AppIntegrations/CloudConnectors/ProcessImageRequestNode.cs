using System.IO;

namespace NodeLibrary.CloudConnectorNodes;

// Internal workflow node responsible for processing Image AI requests. This node is intentionally hidden from the node selector.
public class ProcessImageRequestNode : BaseNode
{
    // IMPORTANT NOTE: image models can take a minute; the runner uses the same 5-minute budget as the Test tab.
    private static readonly HttpClient _httpClient = new() { Timeout = TimeSpan.FromMinutes(5) };

    private const int MaxReferenceImages = 4;
    private const long MaxReferenceTotalBytes = 10L * 1024 * 1024;
    private const string ReferenceLimitMessage = "You can attach up to 4 reference images with a combined size of 10 MB.";
    private const string EmptyPromptMessage = "Enter a prompt first.";

    [DisplayName("Model Configuration")]
    public required InArgument<JsonElement> ModelConfig { get; set; }

    [DisplayName("Prompt")]
    public InArgument<string> Prompt { get; set; } = new InArgument<string>();

    [DisplayName("Operation")]
    public InArgument<string> Operation { get; set; } = new InArgument<string>();

    [DisplayName("Reference Images")]
    public InArgument<List<string>> ReferenceImages { get; set; } = new InArgument<List<string>>();

    [DisplayName("Aspect Ratio")]
    public InArgument<string> ImageSize { get; set; } = new InArgument<string>();

    [DisplayName("Quality")]
    public InArgument<string> ImageQuality { get; set; } = new InArgument<string>();

    [DisplayName("Result")]
    public OutArgument<JsonElement> Result { get; set; } = new OutArgument<JsonElement>();

    protected override async Task ExecuteAsync(INodeContext context)
    {
        try
        {
            // Retrieve the workflow inputs required to process the request.
            var modelConfig = ModelConfig.Get(context);
            var prompt = Prompt.Get(context);
            if (string.IsNullOrWhiteSpace(prompt))
                throw new ArgumentException(EmptyPromptMessage);
            // The selected operation drives the API; a missing value keeps the
            // node's default (generate) so a flow saved without it still runs.
            var operation = (Operation.Get(context) ?? "").Trim().ToLowerInvariant();
            if (string.IsNullOrEmpty(operation))
                operation = "generate";
            var referenceImages = FormatReferenceImages(ReferenceImages.Get(context));

            var flowMetadata = FlowMetadata.Get(context) ?? throw new InvalidOperationException("Agent metadata is required");
            var callerContext = CallerContext.Get(context) ?? throw new InvalidOperationException("Caller context is required");

            // Resolve the application base URL from the caller context and construct the Image API endpoint.
            var baseUrl = callerContext.AppBaseUrl ?? throw new InvalidOperationException("App base URL is required");
            if (string.IsNullOrWhiteSpace(baseUrl))
                throw new InvalidOperationException("App base URL is required");
            // IMPORTANT NOTE: AppBaseUrl is configured as a bare host, so it must be made absolute here.
            var normalizedBaseUrl = baseUrl.StartsWith("http://", StringComparison.OrdinalIgnoreCase) ||
                                    baseUrl.StartsWith("https://", StringComparison.OrdinalIgnoreCase)
                ? baseUrl.TrimEnd('/')
                : $"https://{baseUrl.TrimEnd('/')}";
            var apiUrl = $"{normalizedBaseUrl}/llmpipeline/api/v2/llm/images/generate";

            // One endpoint runs every image prompt; references are optional context.
            var requestObj = new
            {
                provider = GetStringProperty(modelConfig, "provider"),
                model = GetStringProperty(modelConfig, "model"),
                prompt = prompt ?? "",
                operation = operation,
                reference_images = referenceImages,
                size = NullIfBlank(ImageSize.Get(context)),
                quality = NullIfBlank(ImageQuality.Get(context)),
                credential_name = CredentialReferenceHelper.Read(modelConfig),

                // Metadata used for request tracking and auditing.
                ref_type = "Agent",
                ref_id = flowMetadata.Id,
                ref_name = flowMetadata.Name,
                action = "AgentExecution"
            };

            var requestJson = JsonSerializer.Serialize(requestObj);

            using var request = new HttpRequestMessage(HttpMethod.Post, apiUrl);

            // Configure the request headers.
            request.Headers.Accept.Add(
                new MediaTypeWithQualityHeaderValue("application/json"));

            request.Headers.Authorization =
                new AuthenticationHeaderValue("Bearer", callerContext.AccessToken);

            // Forward the execution environment so backend resources resolve in the same env.
            NodeHttpHeaders.ApplyEnvHeader(request, callerContext);
            NodeHttpHeaders.ApplySpaceHeader(request, callerContext.SpaceId);

            // Attach the serialized JSON payload.
            request.Content = new StringContent(
                requestJson,
                Encoding.UTF8,
                "application/json");

            // Submit the generation request to the backend service.
            var response = await _httpClient.SendAsync(request);

            // Surface the API's friendly reason (missing credential, refused prompt,
            // unsupported reference) instead of only the status code.
            if (!response.IsSuccessStatusCode)
            {
                var errorContent = await response.Content.ReadAsStringAsync();
                throw new InvalidOperationException(
                    ReadableApiError(errorContent, (int)response.StatusCode));
            }

            // Read and parse the service response.
            var responseContent = await response.Content.ReadAsStringAsync();

            using var responseDoc = JsonDocument.Parse(responseContent);

            // The complete response (image and/or text plus metadata) travels to the next node.
            Result.Set(context, responseDoc.RootElement.Clone());

            StatusMessage.Set(context, "Request processed successfully.");
            IsSuccess.Set(context, true);
        }
        catch (Exception ex)
        {
            // Expose the root cause of the failure to the workflow.
            StatusMessage.Set(context, $"Error: {ex.GetBaseException().Message}");
            IsSuccess.Set(context, false);
        }
    }

    /// <summary>
    /// Normalizes reference image inputs into data URLs or https URLs.
    ///
    /// Data URLs are forwarded unchanged; local PNG/JPEG/WebP files are read and
    /// encoded; https URLs are forwarded for the server to download and validate.
    /// Anything else fails with a readable message instead of sending an
    /// unusable reference to the provider.
    /// </summary>
    private static List<string> FormatReferenceImages(List<string>? references)
    {
        var formatted = new List<string>();
        long totalBytes = 0;

        if (references == null)
            return formatted;

        foreach (var reference in references)
        {
            if (string.IsNullOrWhiteSpace(reference))
                continue;

            // Remove surrounding brackets and quotation marks that may be
            // introduced by workflow serialization.
            var value = reference.Trim().Trim('[', ']', '"');

            if (value.StartsWith("data:", StringComparison.OrdinalIgnoreCase))
            {
                totalBytes += EstimatedDataUrlBytes(value);
                formatted.Add(value);
            }
            else if (value.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
            {
                formatted.Add(value);
            }
            else if (value.StartsWith("http://", StringComparison.OrdinalIgnoreCase) ||
                     value.StartsWith("file:", StringComparison.OrdinalIgnoreCase))
            {
                throw new ArgumentException(
                    "Only https:// image URLs are accepted as references.");
            }
            else
            {
                if (!File.Exists(value))
                {
                    throw new ArgumentException(
                        $"Reference image '{value}' was not found. Use an existing PNG, JPEG or WebP file, a data URL, or an https:// image URL.");
                }

                var mimeType = GetImageMimeType(Path.GetExtension(value));
                if (mimeType == null)
                {
                    throw new ArgumentException(
                        $"Reference image '{value}' must be a PNG, JPEG or WebP file.");
                }

                var bytes = File.ReadAllBytes(value);
                totalBytes += bytes.LongLength;
                formatted.Add($"data:{mimeType};base64,{Convert.ToBase64String(bytes)}");
            }

            if (formatted.Count > MaxReferenceImages || totalBytes > MaxReferenceTotalBytes)
                throw new ArgumentException(ReferenceLimitMessage);
        }

        return formatted;
    }

    private static long EstimatedDataUrlBytes(string dataUrl)
    {
        var comma = dataUrl.IndexOf(',');
        if (comma < 0)
            return 0;
        return ((long)(dataUrl.Length - comma - 1) * 3) / 4;
    }

    private static string? GetImageMimeType(string fileExtension)
    {
        switch (fileExtension.ToLowerInvariant())
        {
            case ".png": return "image/png";
            case ".jpg":
            case ".jpeg": return "image/jpeg";
            case ".webp": return "image/webp";
            default: return null;
        }
    }

    /// <summary>
    /// Reads the API's friendly failure reason so the flow shows it instead of only
    /// the status code. The llmpipeline answers HTTPException with its detail as
    /// a string or a validation list; a gateway may answer HTML, which is never surfaced.
    /// </summary>
    private static string ReadableApiError(string responseContent, int statusCode)
    {
        var trimmed = responseContent.Trim();

        if (trimmed.StartsWith("{", StringComparison.Ordinal))
        {
            try
            {
                using var errorDoc = JsonDocument.Parse(trimmed);
                if (errorDoc.RootElement.ValueKind == JsonValueKind.Object &&
                    errorDoc.RootElement.TryGetProperty("detail", out var detail))
                {
                    var message = ReadDetailValue(detail);
                    if (!string.IsNullOrWhiteSpace(message))
                    {
                        return message;
                    }
                }
            }
            catch (JsonException)
            {
                // Fall through to the status-only message below.
            }
        }
        else if (trimmed.Length > 0 && !trimmed.StartsWith("<", StringComparison.Ordinal))
        {
            return trimmed.Length <= 500 ? trimmed : trimmed[..500];
        }

        return $"The image API rejected the request (HTTP {statusCode}).";
    }

    /// <summary>
    /// Unpacks a FastAPI detail value (string, validation list, or nested object) into one line.
    /// </summary>
    private static string? ReadDetailValue(JsonElement detail)
    {
        if (detail.ValueKind == JsonValueKind.String)
        {
            var message = detail.GetString();
            return string.IsNullOrWhiteSpace(message) ? null : message;
        }

        if (detail.ValueKind == JsonValueKind.Array)
        {
            var parts = new List<string>();
            foreach (var item in detail.EnumerateArray())
            {
                if (item.ValueKind == JsonValueKind.String)
                {
                    var text = item.GetString();
                    if (!string.IsNullOrWhiteSpace(text))
                        parts.Add(text);
                }
                else if (item.ValueKind == JsonValueKind.Object)
                {
                    string? message = null;
                    string? location = null;
                    if (item.TryGetProperty("msg", out var msg) && msg.ValueKind == JsonValueKind.String)
                        message = msg.GetString();
                    if (item.TryGetProperty("loc", out var loc) && loc.ValueKind == JsonValueKind.Array)
                    {
                        var segments = loc.EnumerateArray()
                            .Where(segment => segment.ValueKind == JsonValueKind.String
                                && segment.GetString() != "body")
                            .Select(segment => segment.GetString());
                        location = string.Join(".", segments);
                    }
                    var combined = !string.IsNullOrWhiteSpace(location) && !string.IsNullOrWhiteSpace(message)
                        ? $"{location}: {message}"
                        : message;
                    if (!string.IsNullOrWhiteSpace(combined))
                        parts.Add(combined);
                }
            }
            return parts.Count > 0 ? string.Join("; ", parts) : null;
        }

        if (detail.ValueKind == JsonValueKind.Object)
        {
            foreach (var key in new[] { "message", "detail", "error" })
            {
                if (detail.TryGetProperty(key, out var nested))
                {
                    var message = ReadDetailValue(nested);
                    if (!string.IsNullOrWhiteSpace(message))
                        return message;
                }
            }
        }

        return null;
    }

    /// <summary>
    /// Retrieves a string property from a <see cref="JsonElement"/>.
    /// Returns null if the property is missing or the element is null.
    /// </summary>
    private static string? GetStringProperty(JsonElement element, string propertyName)
    {
        if (element.ValueKind is JsonValueKind.Undefined or JsonValueKind.Null)
            return null;

        return element.TryGetProperty(propertyName, out var prop)
            ? prop.GetString()
            : null;
    }

    private static string? NullIfBlank(string? value) =>
        string.IsNullOrWhiteSpace(value) ? null : value.Trim();
}
