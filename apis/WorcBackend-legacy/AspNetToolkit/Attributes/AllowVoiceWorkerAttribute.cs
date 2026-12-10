using Microsoft.AspNetCore.Authorization;

namespace AspNetToolkit.Attributes;

/// <summary>
/// Accepts the voice worker credential beside user sign-ins on an endpoint the voice worker calls.
/// </summary>
[AttributeUsage(AttributeTargets.Class | AttributeTargets.Method)]
public class AllowVoiceWorkerAttribute : AuthorizeAttribute
{
    /// <summary>The authentication scheme that validates the voice worker credential.</summary>
    public const string Scheme = "VoiceWorker";

    /// <summary>Authenticates the request with the user scheme or the voice worker scheme.</summary>
    public AllowVoiceWorkerAttribute()
    {
        AuthenticationSchemes = $"{JwtBearerDefaults.AuthenticationScheme},{Scheme}";
    }
}
