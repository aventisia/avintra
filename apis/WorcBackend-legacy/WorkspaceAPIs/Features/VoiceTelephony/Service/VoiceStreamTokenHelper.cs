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

    /// <summary>The vault credential name for the Twilio account that placed the call.</summary>
    public string CredentialName { get; init; } = string.Empty;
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
        string credentialName,
        Guid? transferId = null)
    {
        var now = DateTimeOffset.UtcNow;
        var expiresOn = now.Add(Lifetime);
        var claims = new Dictionary<string, object>
        {
            ["tntid"] = tenantId.ToString(),
            ["conversation_id"] = conversationId.ToString(),
            ["room_name"] = roomName,
            ["transfer_id"] = (transferId ?? Guid.NewGuid()).ToString(),
            ["side"] = "human",
            ["briefing"] = briefing,
            ["caller_identity"] = callerIdentity,
            ["credential_name"] = credentialName,
            ["scope"] = Scope,
            [JwtRegisteredClaimNames.Jti] = Guid.NewGuid().ToString(),
        };

        var signingCredentials = new SigningCredentials(
            new SymmetricSecurityKey(Encoding.UTF8.GetBytes(environmentConfig.JwtSecretKey)),
            SecurityAlgorithms.HmacSha512);

        var descriptor = new SecurityTokenDescriptor
        {
            Issuer = $"https://{environmentConfig.AppBaseUrl}",
            Audience = $"https://{environmentConfig.AppBaseUrl}",
            Claims = claims,
            IssuedAt = now.UtcDateTime,
            Expires = expiresOn.UtcDateTime,
            SigningCredentials = signingCredentials,
        };

        var handler = new Microsoft.IdentityModel.JsonWebTokens.JsonWebTokenHandler();
        handler.SetDefaultTimesOnTokenCreation = false;
        return (handler.CreateToken(descriptor), expiresOn);
    }

    /// <summary>
    /// Verifies a telephony credential and returns its claims, or null when it is invalid.
    /// </summary>
    public static VoiceTelephonyToken? ValidateTransferToken(
        EnvironmentConfig environmentConfig,
        string token)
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

            if (principal.FindFirstValue("scope") != Scope ||
                principal.FindFirstValue("side") != "human")
                return null;

            var tenantId = Guid.TryParse(principal.FindFirstValue("tntid"), out var parsedTenantId)
                ? parsedTenantId
                : Guid.Empty;
            var conversationId = Guid.TryParse(
                principal.FindFirstValue("conversation_id"),
                out var parsedConversationId)
                ? parsedConversationId
                : Guid.Empty;
            var roomName = principal.FindFirstValue("room_name") ?? string.Empty;
            if (tenantId == Guid.Empty ||
                conversationId == Guid.Empty ||
                string.IsNullOrWhiteSpace(roomName))
                return null;

            return new VoiceTelephonyToken
            {
                TenantId = tenantId,
                ConversationId = conversationId,
                RoomName = roomName,
                TransferId = Guid.TryParse(principal.FindFirstValue("transfer_id"), out var transferId)
                    ? transferId
                    : Guid.Empty,
                Side = principal.FindFirstValue("side") ?? string.Empty,
                Briefing = principal.FindFirstValue("briefing") ?? string.Empty,
                CallerIdentity = principal.FindFirstValue("caller_identity") ?? string.Empty,
                CredentialName = principal.FindFirstValue("credential_name") ?? string.Empty,
            };
        }
        catch (Exception exception) when (exception is SecurityTokenException or ArgumentException)
        {
            return null;
        }
    }
}
