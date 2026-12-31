using ExecutorLibrary.Helpers;
using Microsoft.IdentityModel.Tokens;
using System.IdentityModel.Tokens.Jwt;

namespace WorkspaceAPIs.Helpers;

public sealed record QueueRunClaim(
    Guid TenantId,
    Guid JobId,
    Guid FlowId,
    Guid FlowVersionId,
    ConfigureEnvironmentType EnvType,
    IReadOnlySet<Guid> FlowIds);

public static class QueueRunClaimHelper
{
    public const string HeaderName = "X-Queue-Run-Claim";
    public const string ClaimType = "queue-run";

    private const string TenantClaim = "tntid";
    private const string JobClaim = "job";
    private const string FlowClaim = "flw";
    private const string FlowVersionClaim = "fv";
    private const string ClaimTypeProperty = "ctyp";
    private const string AudienceSuffix = "/queue-run";
    private const int DefaultMaxExecutionTimeInMinutes = 30;
    private const int ClaimLifetimeBufferMinutes = 10;

    private static string GetAudience(EnvironmentConfig environmentConfig)
        => $"https://{environmentConfig.AppBaseUrl}{AudienceSuffix}";

    /// <summary>
    /// Signs a short-lived run claim that binds queue-node calls to the tenant, job, flow and flow version.
    /// </summary>
    public static string CreateClaim(
        EnvironmentConfig environmentConfig,
        Guid tenantId,
        Guid jobId,
        Guid flowId,
        Guid flowVersionId,
        JsonDocument? flowVersionSettings = null)
    {
        var expiresOn = DateTimeOffset.UtcNow.AddMinutes(GetClaimLifetimeMinutes(environmentConfig, flowVersionSettings));

        var claims = new Dictionary<string, object>
        {
            [TenantClaim] = tenantId.ToString(),
            [JobClaim] = jobId.ToString(),
            [FlowClaim] = flowId.ToString(),
            [FlowVersionClaim] = flowVersionId.ToString(),
            [ClaimTypeProperty] = ClaimType,
            [JwtRegisteredClaimNames.Jti] = Guid.NewGuid().ToString(),
        };

        var signingCredentials = new SigningCredentials(
            new SymmetricSecurityKey(Encoding.UTF8.GetBytes(environmentConfig.JwtSecretKey)),
            SecurityAlgorithms.HmacSha512);

        var descriptor = new SecurityTokenDescriptor
        {
            Issuer = $"https://{environmentConfig.AppBaseUrl}",
            Audience = GetAudience(environmentConfig),
            Claims = claims,
            IssuedAt = DateTime.UtcNow,
            Expires = expiresOn.UtcDateTime,
            SigningCredentials = signingCredentials
        };

        var handler = new Microsoft.IdentityModel.JsonWebTokens.JsonWebTokenHandler
        {
            SetDefaultTimesOnTokenCreation = false
        };

        return handler.CreateToken(descriptor);
    }

    private static int GetClaimLifetimeMinutes(EnvironmentConfig environmentConfig, JsonDocument? flowVersionSettings)
    {
        var maxExecutionTimeInMinutes = DefaultMaxExecutionTimeInMinutes;
        if (flowVersionSettings != null)
        {
            try
            {
                var executionSettings = flowVersionSettings.RootElement.Deserialize<ExecutionSettings>(
                    new JsonSerializerOptions { PropertyNameCaseInsensitive = true });
                if (executionSettings?.MaxExecutionTimeInMinutes > 0)
                {
                    maxExecutionTimeInMinutes = executionSettings.MaxExecutionTimeInMinutes;
                }
            }
            catch (System.Text.Json.JsonException)
            {
            }
        }

        var lifetimeMinutes = Math.Max(
            environmentConfig.JwtValidityInMinutes,
            (long)maxExecutionTimeInMinutes + ClaimLifetimeBufferMinutes);
        return (int)Math.Clamp(lifetimeMinutes, 1, 60 * 24 * 365);
    }

    /// <summary>
    /// Validates the run claim token and confirms the referenced job is running with the same flow version.
    /// </summary>
    public static async Task<QueueRunClaim?> ValidateAsync(
        HttpContext? httpContext,
        EnvironmentConfig environmentConfig,
        IUnitOfWork unitOfWork,
        Guid currentTenantId)
    {
        var headerValue = httpContext?.Request.Headers[HeaderName].ToString();
        if (string.IsNullOrWhiteSpace(headerValue))
        {
            return null;
        }

        var claim = ParseAndValidateToken(headerValue, environmentConfig, currentTenantId);
        if (claim == null)
        {
            return null;
        }

        var job = await unitOfWork.JobRepo
            .GetByConditionAsync(j => j.Id == claim.JobId && j.TenantId == currentTenantId)
            .IgnoreQueryFilters()
            .Include(j => j.FlowVersion)
                .ThenInclude(v => v!.Flow)
            .AsNoTracking()
            .SingleOrDefaultAsync();

        if (job == null ||
            job.Status != JobStatusEnum.Running ||
            job.FlowVersionId != claim.FlowVersionId ||
            job.FlowVersion == null ||
            job.FlowVersion.TenantId != currentTenantId ||
            job.FlowVersion.FlowId != claim.FlowId)
        {
            return null;
        }

        var envType = job.FlowVersion.IsPublished
            ? ConfigureEnvironmentType.Prod
            : ConfigureEnvironmentType.Dev;
        var subFlowVersions = await ResourceFlowAccessHelpers.CollectAccessibleSubFlowVersionsAsync(
            unitOfWork,
            currentTenantId,
            job.FlowVersion,
            ReactFlowHelper.Parse(job.FlowVersion.ReactFlowObject));
        var flowIds = new HashSet<Guid> { job.FlowVersion.FlowId };
        foreach (var subFlowVersion in subFlowVersions)
        {
            flowIds.Add(subFlowVersion.FlowId);
        }

        return claim with { EnvType = envType, FlowIds = flowIds };
    }

    private static QueueRunClaim? ParseAndValidateToken(
        string token,
        EnvironmentConfig environmentConfig,
        Guid currentTenantId)
    {
        try
        {
            var validationParameters = new TokenValidationParameters
            {
                ValidateIssuer = true,
                ValidIssuer = $"https://{environmentConfig.AppBaseUrl}",
                ValidateAudience = true,
                ValidAudience = GetAudience(environmentConfig),
                ValidateLifetime = true,
                RequireExpirationTime = true,
                ValidateIssuerSigningKey = true,
                IssuerSigningKey = new SymmetricSecurityKey(Encoding.UTF8.GetBytes(environmentConfig.JwtSecretKey)),
                ValidAlgorithms = [SecurityAlgorithms.HmacSha512],
                ClockSkew = TimeSpan.Zero
            };

            var handler = new JwtSecurityTokenHandler();
            var principal = handler.ValidateToken(token, validationParameters, out _);

            if (principal.FindFirst(ClaimTypeProperty)?.Value != ClaimType)
            {
                return null;
            }

            if (!Guid.TryParse(principal.FindFirst(TenantClaim)?.Value, out var tenantId) ||
                !Guid.TryParse(principal.FindFirst(JobClaim)?.Value, out var jobId) ||
                !Guid.TryParse(principal.FindFirst(FlowClaim)?.Value, out var flowId) ||
                !Guid.TryParse(principal.FindFirst(FlowVersionClaim)?.Value, out var flowVersionId))
            {
                return null;
            }

            if (tenantId != currentTenantId)
            {
                return null;
            }

            return new QueueRunClaim(
                tenantId,
                jobId,
                flowId,
                flowVersionId,
                ConfigureEnvironmentType.Dev,
                new HashSet<Guid> { flowId });
        }
        catch
        {
            return null;
        }
    }
}
