using System.Net.Http.Headers;

namespace AccountsAPIs.Helpers;

/// <summary>
/// Builds authenticated HTTP clients for AccountsAPIs calls to WorkspaceAPIs.
/// </summary>
public static class WorkspaceApiHelpers
{
    /// <summary>
    /// Creates an HTTP client that forwards the caller's bearer token when present.
    /// </summary>
    public static HttpClient CreateClient(IHttpClientFactory httpClientFactory, string? jwt)
    {
        var httpClient = httpClientFactory.CreateClient();
        if (!string.IsNullOrEmpty(jwt) && jwt != "jwt-not-found")
            httpClient.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", jwt);
        return httpClient;
    }
}
