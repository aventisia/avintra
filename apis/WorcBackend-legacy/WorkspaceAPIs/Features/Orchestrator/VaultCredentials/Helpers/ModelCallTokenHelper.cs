using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;

namespace WorkspaceAPIs.Helpers;

public static class ModelCallTokenHelper
{
    public const string HeaderName = "X-Model-Call-Token";

    /// <summary>
    /// Returns true when the request carries a live, signed model-call token minted for exactly this credential name and the request's tenant.
    /// </summary>
    public static async Task<bool> IsValidAsync(HttpContext httpContext, EnvironmentConfig environmentConfig, string credentialName)
    {
        return await ValidateAsync(httpContext, environmentConfig, credentialName) is not null;
    }

    /// <summary>
    /// Returns what a tenant-level credential lookup may reach for this request: <see cref="TenantCredentialAccessEnum.None"/> without a valid token,
    /// <see cref="TenantCredentialAccessEnum.ProviderCredentials"/> for a model-call token, and <see cref="TenantCredentialAccessEnum.All"/> only for a
    /// model-listing token (claim <c>lst</c>) sent by a tenant admin, so an admin can list a credential's models before an enabled provider uses it.
    /// </summary>
    public static async Task<TenantCredentialAccessEnum> ResolveTenantAccessAsync(HttpContext httpContext, EnvironmentConfig environmentConfig, string credentialName)
    {
        var isListing = await ValidateAsync(httpContext, environmentConfig, credentialName);
        if (isListing is null)
            return TenantCredentialAccessEnum.None;

        return isListing.Value && httpContext.User.IsInRole(CustomRolesEnum.TA.ToString())
            ? TenantCredentialAccessEnum.All
            : TenantCredentialAccessEnum.ProviderCredentials;
    }

    private static async Task<bool?> ValidateAsync(HttpContext httpContext, EnvironmentConfig environmentConfig, string credentialName)
    {
        var token = httpContext.Request.Headers[HeaderName].ToString();
        if (string.IsNullOrWhiteSpace(token) || string.IsNullOrWhiteSpace(environmentConfig.JwtSecretKey))
            return null;

        var currentTenantId = httpContext.RequestServices.GetRequiredService<ICurrentTenantService>().CurrentTenantId;

        try
        {
            var result = await new JsonWebTokenHandler().ValidateTokenAsync(token, new TokenValidationParameters
            {
                ValidateIssuer = true,
                ValidIssuer = $"https://{environmentConfig.AppBaseUrl}",
                ValidateAudience = true,
                ValidAudience = $"https://{environmentConfig.AppBaseUrl}/model-credential",
                ValidateIssuerSigningKey = true,
                IssuerSigningKey = new SymmetricSecurityKey(Encoding.UTF8.GetBytes(environmentConfig.JwtSecretKey)),
                ValidAlgorithms = new[] { SecurityAlgorithms.HmacSha512 },
                ValidateLifetime = true,
                RequireExpirationTime = true,
                ClockSkew = TimeSpan.FromSeconds(5)
            });

            var isValid = result.IsValid &&
                result.Claims.TryGetValue("cred", out var credential) &&
                string.Equals(credential as string, credentialName, StringComparison.Ordinal) &&
                result.Claims.TryGetValue("tid", out var tenantClaim) &&
                Guid.TryParse(tenantClaim as string, out var tokenTenantId) &&
                currentTenantId != Guid.Empty &&
                tokenTenantId == currentTenantId;
            if (!isValid)
                return null;

            return result.Claims.TryGetValue("lst", out var listing) && listing is true;
        }
        catch
        {
            return null;
        }
    }
}
