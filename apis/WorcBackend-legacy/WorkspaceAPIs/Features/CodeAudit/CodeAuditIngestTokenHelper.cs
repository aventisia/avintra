using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;

namespace WorkspaceAPIs.Helpers;

public static class CodeAuditIngestTokenHelper
{
    public const string HeaderName = "X-Code-Audit-Token";

    /// <summary>
    /// Returns true when the request carries a live token the LLM Pipeline signed for this user, tenant and audience.
    /// </summary>
    public static async Task<bool> IsValidAsync(HttpContext? httpContext, EnvironmentConfig environmentConfig, Guid userId, Guid tenantId, string headerName = HeaderName, string audience = "code-audit")
    {
        var token = httpContext?.Request.Headers[headerName].ToString();
        if (string.IsNullOrWhiteSpace(token) || string.IsNullOrWhiteSpace(environmentConfig.JwtSecretKey))
            return false;

        try
        {
            var result = await new JsonWebTokenHandler().ValidateTokenAsync(token, new TokenValidationParameters
            {
                ValidateIssuer = true,
                ValidIssuer = $"https://{environmentConfig.AppBaseUrl}",
                ValidateAudience = true,
                ValidAudience = $"https://{environmentConfig.AppBaseUrl}/{audience}",
                ValidateIssuerSigningKey = true,
                IssuerSigningKey = new SymmetricSecurityKey(Encoding.UTF8.GetBytes(environmentConfig.JwtSecretKey)),
                ValidAlgorithms = new[] { SecurityAlgorithms.HmacSha512 },
                ValidateLifetime = true,
                RequireExpirationTime = true,
                ClockSkew = TimeSpan.FromSeconds(5)
            });

            return result.IsValid &&
                result.Claims.TryGetValue("uid", out var userClaim) &&
                Guid.TryParse(userClaim as string, out var tokenUserId) &&
                tokenUserId == userId &&
                result.Claims.TryGetValue("tid", out var tenantClaim) &&
                Guid.TryParse(tenantClaim as string, out var tokenTenantId) &&
                tokenTenantId == tenantId;
        }
        catch
        {
            return false;
        }
    }
}
