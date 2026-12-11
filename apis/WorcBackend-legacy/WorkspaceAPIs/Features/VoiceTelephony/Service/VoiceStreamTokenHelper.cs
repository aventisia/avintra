using Microsoft.IdentityModel.Tokens;
using System.IdentityModel.Tokens.Jwt;

namespace WorkspaceAPIs.Features.VoiceTelephony.Service;

/// <summary>
/// The claims carried by one voice-telephony credential.
/// </summary>
public sealed class VoiceTelephonyToken
{
    /// <summary>The tenant that owns the escalation.</summary>
    public Guid TenantId { get; init; }

    /// <summary>The voice conversation being escalated.</summary>
    public Guid ConversationId { get; init; }

    /// <summary>The LiveKit room the human joins.</summary>
    public string RoomName { get; init; } = string.Empty;

    /// <summary>The escalation attempt identifier.</summary>
    public Guid TransferId { get; init; }

    /// <summary>The leg the token is for: <c>human</c>.</summary>
    public string Side { get; init; } = string.Empty;

    /// <summary>The briefing spoken to the human.</summary>
    public string Briefing { get; init; } = string.Empty;

    /// <summary>The LiveKit identity of the caller the gateway subscribes to.</summary>
    public string CallerIdentity { get; init; } = string.Empty;
}

/// <summary>
/// The claims carried by one outbound phone call that has not been answered yet.
/// </summary>
public sealed class VoiceOutboundCallToken
{
    /// <summary>The tenant that owns the call.</summary>
    public Guid TenantId { get; init; }

    /// <summary>The published VoiceAgent flow the call runs.</summary>
    public Guid FlowId { get; init; }

    /// <summary>The published flow version the call runs.</summary>
    public Guid FlowVersionId { get; init; }

    /// <summary>The workspace user that owns the anonymous conversation.</summary>
    public Guid OwnerUserId { get; init; }

    /// <summary>The validated host variable overrides.</summary>
    public Dictionary<string, string> Variables { get; init; } = new(StringComparer.Ordinal);
}

/// <summary>
/// The claims carried by one caller-side gateway credential.
/// </summary>
public sealed class VoiceCallerToken
{
    /// <summary>The tenant that owns the call.</summary>
    public Guid TenantId { get; init; }

    /// <summary>The voice conversation the caller joined.</summary>
    public Guid ConversationId { get; init; }

    /// <summary>The LiveKit room the gateway joins as the caller.</summary>
    public string RoomName { get; init; } = string.Empty;

    /// <summary>The LiveKit identity the gateway publishes as.</summary>
    public string CallerIdentity { get; init; } = string.Empty;
}

/// <summary>
/// Mints and verifies the short-lived credential that the Twilio webhooks and the phone
/// media gateway use. It is signed with the shared platform secret and scoped to one attempt.
/// </summary>
public static class VoiceStreamTokenHelper
{
    /// <summary>The scope value every telephony credential carries.</summary>
    public const string Scope = "voice-telephony";

    /// <summary>The lifetime of one telephony credential.</summary>
    public static readonly TimeSpan Lifetime = TimeSpan.FromHours(1);

    /// <summary>The lifetime of the outbound answer binding, which only needs to survive ringing.</summary>
    public static readonly TimeSpan OutboundAnswerLifetime = TimeSpan.FromMinutes(10);

    /// <summary>
    /// Creates one telephony credential for a phone escalation attempt.
    /// </summary>
    public static (string Token, DateTimeOffset ExpiresOn) CreateTransferToken(
        EnvironmentConfig environmentConfig,
        Guid tenantId,
        Guid conversationId,
        string roomName,
        string briefing,
        string callerIdentity,
        Guid? transferId = null)
    {
        var claims = new Dictionary<string, object>
        {
            ["tntid"] = tenantId.ToString(),
            ["conversation_id"] = conversationId.ToString(),
            ["room_name"] = roomName,
            ["transfer_id"] = (transferId ?? Guid.NewGuid()).ToString(),
            ["side"] = "human",
            ["briefing"] = briefing,
            ["caller_identity"] = callerIdentity,
            ["scope"] = Scope,
            [JwtRegisteredClaimNames.Jti] = Guid.NewGuid().ToString(),
        };

        return CreateToken(environmentConfig, claims, Lifetime);
    }

    /// <summary>
    /// Verifies a telephony credential and returns its claims, or null when it is invalid.
    /// </summary>
    public static VoiceTelephonyToken? ValidateTransferToken(
        EnvironmentConfig environmentConfig,
        string token)
    {
        var principal = ValidateToken(environmentConfig, token, "human");
        if (principal is null)
            return null;

        var conversationId = ReadGuid(principal, "conversation_id");
        var roomName = principal.FindFirstValue("room_name") ?? string.Empty;
        if (conversationId == Guid.Empty || string.IsNullOrWhiteSpace(roomName))
            return null;

        return new VoiceTelephonyToken
        {
            TenantId = ReadGuid(principal, "tntid"),
            ConversationId = conversationId,
            RoomName = roomName,
            TransferId = ReadGuid(principal, "transfer_id"),
            Side = principal.FindFirstValue("side") ?? string.Empty,
            Briefing = principal.FindFirstValue("briefing") ?? string.Empty,
            CallerIdentity = principal.FindFirstValue("caller_identity") ?? string.Empty,
        };
    }

    /// <summary>
    /// Creates the signed binding for one outbound call that Twilio answers later.
    /// </summary>
    public static (string Token, DateTimeOffset ExpiresOn) CreateOutboundCallToken(
        EnvironmentConfig environmentConfig,
        Guid tenantId,
        Guid flowId,
        Guid flowVersionId,
        Guid ownerUserId,
        IReadOnlyDictionary<string, string>? variables)
    {
        var claims = new Dictionary<string, object>
        {
            ["tntid"] = tenantId.ToString(),
            ["flow_id"] = flowId.ToString(),
            ["flow_version_id"] = flowVersionId.ToString(),
            ["owner_user_id"] = ownerUserId.ToString(),
            ["side"] = "outbound",
            ["variables"] = SerializeVariables(variables),
            ["scope"] = Scope,
            [JwtRegisteredClaimNames.Jti] = Guid.NewGuid().ToString(),
        };

        return CreateToken(environmentConfig, claims, OutboundAnswerLifetime);
    }

    /// <summary>
    /// Verifies an outbound call binding, or null when it is invalid.
    /// </summary>
    public static VoiceOutboundCallToken? ValidateOutboundCallToken(
        EnvironmentConfig environmentConfig,
        string token)
    {
        var principal = ValidateToken(environmentConfig, token, "outbound");
        if (principal is null)
            return null;

        var tenantId = ReadGuid(principal, "tntid");
        var flowId = ReadGuid(principal, "flow_id");
        var flowVersionId = ReadGuid(principal, "flow_version_id");
        var ownerUserId = ReadGuid(principal, "owner_user_id");
        if (tenantId == Guid.Empty ||
            flowId == Guid.Empty ||
            flowVersionId == Guid.Empty ||
            ownerUserId == Guid.Empty)
            return null;

        return new VoiceOutboundCallToken
        {
            TenantId = tenantId,
            FlowId = flowId,
            FlowVersionId = flowVersionId,
            OwnerUserId = ownerUserId,
            Variables = DeserializeVariables(principal.FindFirstValue("variables")),
        };
    }

    /// <summary>
    /// Creates the caller-side gateway credential for one inbound or outbound phone call.
    /// </summary>
    public static (string Token, DateTimeOffset ExpiresOn) CreateCallerToken(
        EnvironmentConfig environmentConfig,
        Guid tenantId,
        Guid conversationId,
        string roomName,
        string callerIdentity)
    {
        var claims = new Dictionary<string, object>
        {
            ["tntid"] = tenantId.ToString(),
            ["conversation_id"] = conversationId.ToString(),
            ["room_name"] = roomName,
            ["side"] = "caller",
            ["caller_identity"] = callerIdentity,
            ["scope"] = Scope,
            [JwtRegisteredClaimNames.Jti] = Guid.NewGuid().ToString(),
        };

        return CreateToken(environmentConfig, claims, Lifetime);
    }

    /// <summary>
    /// Verifies a caller-side gateway credential, or null when it is invalid.
    /// </summary>
    public static VoiceCallerToken? ValidateCallerToken(
        EnvironmentConfig environmentConfig,
        string token)
    {
        var principal = ValidateToken(environmentConfig, token, "caller");
        if (principal is null)
            return null;

        var conversationId = ReadGuid(principal, "conversation_id");
        var roomName = principal.FindFirstValue("room_name") ?? string.Empty;
        var callerIdentity = principal.FindFirstValue("caller_identity") ?? string.Empty;
        if (conversationId == Guid.Empty ||
            string.IsNullOrWhiteSpace(roomName) ||
            string.IsNullOrWhiteSpace(callerIdentity))
            return null;

        return new VoiceCallerToken
        {
            TenantId = ReadGuid(principal, "tntid"),
            ConversationId = conversationId,
            RoomName = roomName,
            CallerIdentity = callerIdentity,
        };
    }

    private static (string Token, DateTimeOffset ExpiresOn) CreateToken(
        EnvironmentConfig environmentConfig,
        Dictionary<string, object> claims,
        TimeSpan lifetime)
    {
        var now = DateTimeOffset.UtcNow;
        var expiresOn = now.Add(lifetime);
        var descriptor = new SecurityTokenDescriptor
        {
            Issuer = $"https://{environmentConfig.AppBaseUrl}",
            Audience = $"https://{environmentConfig.AppBaseUrl}",
            Claims = claims,
            IssuedAt = now.UtcDateTime,
            Expires = expiresOn.UtcDateTime,
            SigningCredentials = new SigningCredentials(
                new SymmetricSecurityKey(Encoding.UTF8.GetBytes(environmentConfig.JwtSecretKey)),
                SecurityAlgorithms.HmacSha512),
        };

        var handler = new Microsoft.IdentityModel.JsonWebTokens.JsonWebTokenHandler();
        handler.SetDefaultTimesOnTokenCreation = false;
        return (handler.CreateToken(descriptor), expiresOn);
    }

    private static ClaimsPrincipal? ValidateToken(
        EnvironmentConfig environmentConfig,
        string token,
        string side)
    {
        if (string.IsNullOrWhiteSpace(token))
            return null;

        try
        {
            var handler = new JwtSecurityTokenHandler();
            var principal = handler.ValidateToken(token, new TokenValidationParameters
            {
                ValidateIssuer = true,
                ValidIssuer = $"https://{environmentConfig.AppBaseUrl}",
                ValidateAudience = true,
                ValidAudience = $"https://{environmentConfig.AppBaseUrl}",
                ValidateIssuerSigningKey = true,
                IssuerSigningKey = new SymmetricSecurityKey(
                    Encoding.UTF8.GetBytes(environmentConfig.JwtSecretKey)),
                ValidateLifetime = true,
                ClockSkew = TimeSpan.FromSeconds(30),
            }, out _);

            return principal.FindFirstValue("scope") == Scope &&
                principal.FindFirstValue("side") == side
                    ? principal
                    : null;
        }
        catch (Exception exception) when (exception is SecurityTokenException or ArgumentException)
        {
            return null;
        }
    }

    private static Guid ReadGuid(ClaimsPrincipal principal, string claim) =>
        Guid.TryParse(principal.FindFirstValue(claim), out var value) ? value : Guid.Empty;

    private static string SerializeVariables(IReadOnlyDictionary<string, string>? variables) =>
        variables is null || variables.Count == 0
            ? string.Empty
            : System.Text.Json.JsonSerializer.Serialize(variables);

    private static Dictionary<string, string> DeserializeVariables(string? json)
    {
        if (string.IsNullOrWhiteSpace(json))
            return new Dictionary<string, string>(StringComparer.Ordinal);

        try
        {
            return System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, string>>(json)
                ?? new Dictionary<string, string>(StringComparer.Ordinal);
        }
        catch (System.Text.Json.JsonException)
        {
            return new Dictionary<string, string>(StringComparer.Ordinal);
        }
    }
}