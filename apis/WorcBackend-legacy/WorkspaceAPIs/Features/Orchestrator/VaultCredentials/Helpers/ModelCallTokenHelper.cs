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
        var token = httpContext.Request.Headers[HeaderName].ToString();
        if (string.IsNullOrWhiteSpace(token) || string.IsNullOrWhiteSpace(environmentConfig.JwtSecretKey))
            return false;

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

            return result.IsValid &&
                result.Claims.TryGetValue("cred", out var credential) &&
                string.Equals(credential as string, credentialName, StringComparison.Ordinal) &&
                result.Claims.TryGetValue("tid", out var tenantClaim) &&
                Guid.TryParse(tenantClaim as string, out var tokenTenantId) &&
                currentTenantId != Guid.Empty &&
                tokenTenantId == currentTenantId;
        }
        catch
        {
            return false;
        }
    }
}
