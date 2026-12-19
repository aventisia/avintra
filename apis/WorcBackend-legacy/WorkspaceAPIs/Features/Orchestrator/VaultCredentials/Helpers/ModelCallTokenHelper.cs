using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;

namespace WorkspaceAPIs.Helpers;

/// <summary>
/// What a model-call request may reach for a tenant-level credential lookup.
/// </summary>
public sealed record ModelCallAuthorization(
    TenantCredentialAccessEnum TenantAccess,
    string? Provider,
    string? Model,
    string? Capability);

public static class ModelCallTokenHelper
{
    public const string HeaderName = "X-Model-Call-Token";

    private static readonly ModelCallAuthorization NoAccess = new(TenantCredentialAccessEnum.None, null, null, null);

    /// <summary>
    /// Returns true when the request carries a live, signed model-call token minted for exactly this credential name and the request's tenant.
    /// </summary>
    public static async Task<bool> IsValidAsync(HttpContext httpContext, EnvironmentConfig environmentConfig, string credentialName)
    {
        return await ValidateAsync(httpContext, environmentConfig, credentialName) is not null;
    }

    /// <summary>
    /// Returns what a tenant-level credential lookup may reach for this request: <see cref="TenantCredentialAccessEnum.None"/> without a valid token,
    /// <see cref="TenantCredentialAccessEnum.ProviderCredentials"/> with the provider/model/capability binding claimed by a model call, and
    /// <see cref="TenantCredentialAccessEnum.All"/> only for a model-listing token (claim <c>lst</c>) sent by a tenant admin, so an admin can
    /// list a credential's models before an enabled provider uses it.
    /// </summary>
    public static async Task<ModelCallAuthorization> ResolveTenantAuthorizationAsync(
        HttpContext httpContext,
        EnvironmentConfig environmentConfig,
        string credentialName)
    {
        var claims = await ValidateAsync(httpContext, environmentConfig, credentialName);
        if (claims is null)
            return NoAccess;

        if (claims.IsListing)
        {
            return httpContext.User.IsInRole(CustomRolesEnum.TA.ToString())
                ? new ModelCallAuthorization(TenantCredentialAccessEnum.All, null, null, null)
                : NoAccess;
        }

        if (claims.Provider is null || claims.Model is null || claims.Capability is null)
            return NoAccess;

        return new ModelCallAuthorization(
            TenantCredentialAccessEnum.ProviderCredentials,
            claims.Provider,
            claims.Model,
            claims.Capability);
    }

    private static async Task<ModelCallTokenClaims?> ValidateAsync(
        HttpContext httpContext,
        EnvironmentConfig environmentConfig,
        string credentialName)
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

            var isListing = result.Claims.TryGetValue("lst", out var listing) && listing is true;
            return new ModelCallTokenClaims(
                isListing,
                ReadOptionalString(result.Claims, "prv"),
                ReadOptionalString(result.Claims, "mdl"),
                ReadOptionalString(result.Claims, "cap"));
        }
        catch
        {
            return null;
        }
    }

    private static string? ReadOptionalString(System.Collections.Generic.IDictionary<string, object> claims, string name)
    {
        return claims.TryGetValue(name, out var value)
            && value is string text
            && !string.IsNullOrWhiteSpace(text)
                ? text.Trim()
                : null;
    }

    private sealed record ModelCallTokenClaims(
        bool IsListing,
        string? Provider,
        string? Model,
        string? Capability);
}
