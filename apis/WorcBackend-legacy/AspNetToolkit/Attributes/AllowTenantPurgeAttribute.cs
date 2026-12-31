using Microsoft.AspNetCore.Authorization;

namespace AspNetToolkit.Attributes;

/// <summary>
/// Restricts an endpoint to the short-lived internal tenant purge service token.
/// </summary>
[AttributeUsage(AttributeTargets.Class | AttributeTargets.Method)]
public class AllowTenantPurgeAttribute : AuthorizeAttribute
{
    /// <summary>The authentication scheme that validates the tenant purge service token.</summary>
    public const string Scheme = "TenantPurge";

    /// <summary>Authenticates the request with the tenant purge service scheme.</summary>
    public AllowTenantPurgeAttribute()
    {
        AuthenticationSchemes = Scheme;
    }
}
