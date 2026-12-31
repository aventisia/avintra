namespace AspNetToolkit.Utils;

/// <summary>
/// Creates and identifies short-lived service tokens that authorize an internal tenant purge call.
/// </summary>
public static class TenantPurgeTokenUtil
{
    /// <summary>
    /// The JWT audience suffix for the tenant purge service token.
    /// </summary>
    public const string AudienceSuffix = "tenant-purge";

    /// <summary>
    /// The claim carrying the target tenant id.
    /// </summary>
    public const string TenantIdClaim = "tntid";

    /// <summary>
    /// Builds the tenant purge token audience for the deployment.
    /// </summary>
    public static string GetAudience(EnvironmentConfig environmentConfig) =>
        $"https://{environmentConfig.AppBaseUrl}/{AudienceSuffix}";

    /// <summary>
    /// Creates a signed service token scoped to one tenant purge.
    /// </summary>
    public static string CreateToken(EnvironmentConfig environmentConfig, Guid tenantId, TimeSpan? lifetime = null)
    {
        var expiresOn = DateTime.UtcNow.Add(lifetime ?? TimeSpan.FromMinutes(5));
        var claims = new Dictionary<string, object>
        {
            [TenantIdClaim] = tenantId.ToString(),
            [JwtRegisteredClaimNames.Jti] = Guid.NewGuid().ToString(),
        };

        var credentials = new SigningCredentials(
            new SymmetricSecurityKey(Encoding.UTF8.GetBytes(environmentConfig.JwtSecretKey)),
            SecurityAlgorithms.HmacSha512);

        var descriptor = new SecurityTokenDescriptor
        {
            Issuer = $"https://{environmentConfig.AppBaseUrl}",
            Audience = GetAudience(environmentConfig),
            Claims = claims,
            IssuedAt = DateTime.UtcNow,
            Expires = expiresOn,
            SigningCredentials = credentials,
        };

        var handler = new Microsoft.IdentityModel.JsonWebTokens.JsonWebTokenHandler
        {
            SetDefaultTimesOnTokenCreation = false,
        };

        return handler.CreateToken(descriptor);
    }
}
