namespace WorkspaceAPIs.Features.VoiceTelephony.DTOs;

/// <summary>
/// Tenant-wide Twilio telephony values used by every VoiceAgent escalation and phone channel.
/// </summary>
public sealed class TenantTelephonySettingDto
{
    /// <summary>The Twilio vault credential holding the Account SID and Auth Token.</summary>
    [RequiredGuid]
    [JsonPropertyName("twilioCredentialId")]
    public Guid TwilioCredentialId { get; init; }

    /// <summary>The resolved credential name for display.</summary>
    [JsonPropertyName("twilioCredentialName")]
    public string TwilioCredentialName { get; init; } = string.Empty;

    /// <summary>The E.164 caller ID presented on phone calls. Max-20.</summary>
    [StringLength(20)]
    [JsonPropertyName("callerIdNumber")]
    public string CallerIdNumber { get; init; } = string.Empty;

    /// <summary>The default Twilio SIP domain for SIP escalation. Max-200.</summary>
    [StringLength(200)]
    [JsonPropertyName("sipDomain")]
    public string SipDomain { get; init; } = string.Empty;

    /// <summary>The E.164 number presented as From on SIP calls. Max-20.</summary>
    [StringLength(20)]
    [JsonPropertyName("sipFromNumber")]
    public string SipFromNumber { get; init; } = string.Empty;
}

/// <summary>
/// Request to update the tenant-wide Twilio telephony setting.
/// </summary>
public sealed class UpdateTenantTelephonySettingDto
{
    /// <summary>The Twilio vault credential name holding the Account SID and Auth Token.</summary>
    [Required]
    [JsonPropertyName("twilioCredentialName")]
    public string TwilioCredentialName { get; init; } = string.Empty;

    /// <summary>The E.164 caller ID presented on phone calls. Max-20.</summary>
    [StringLength(20)]
    [JsonPropertyName("callerIdNumber")]
    public string CallerIdNumber { get; init; } = string.Empty;

    /// <summary>The default Twilio SIP domain for SIP escalation. Max-200.</summary>
    [StringLength(200)]
    [JsonPropertyName("sipDomain")]
    public string SipDomain { get; init; } = string.Empty;

    /// <summary>The E.164 number presented as From on SIP calls. Max-20.</summary>
    [StringLength(20)]
    [JsonPropertyName("sipFromNumber")]
    public string SipFromNumber { get; init; } = string.Empty;
}

/// <summary>
/// One DTMF option on a phone number that presents a voice agent menu.
/// </summary>
public sealed class TelephonyMenuOptionDto
{
    /// <summary>The one-digit DTMF code. Max-1.</summary>
    [Required]
    [StringLength(1)]
    [JsonPropertyName("digits")]
    public string Digits { get; init; } = string.Empty;

    /// <summary>The published VoiceAgent flow this option starts.</summary>
    [RequiredGuid]
    [JsonPropertyName("flowId")]
    public Guid FlowId { get; init; }
}

/// <summary>
/// One tenant phone number that answers for one VoiceAgent flow or presents a menu.
/// </summary>
public sealed class TelephonyPhoneNumberDto
{
    /// <summary>The phone number record ID.</summary>
    [JsonPropertyName("id")]
    public Guid Id { get; init; }

    /// <summary>The E.164 number Twilio dials. Max-20.</summary>
    [JsonPropertyName("phoneNumber")]
    public string PhoneNumber { get; init; } = string.Empty;

    /// <summary>The VoiceAgent flow this number answers for, or null when it presents a menu.</summary>
    [JsonPropertyName("flowId")]
    public Guid? FlowId { get; init; }

    /// <summary>The greeting spoken before the menu options; empty for a single-agent number. Max-500.</summary>
    [JsonPropertyName("welcomeMessage")]
    public string WelcomeMessage { get; init; } = string.Empty;

    /// <summary>Whether the inbound voice webhook is applied to the number.</summary>
    [JsonPropertyName("voiceUrlApplied")]
    public bool VoiceUrlApplied { get; init; }

    /// <summary>The menu options ordered by digit; empty for a single-agent number.</summary>
    [JsonPropertyName("menuOptions")]
    public List<TelephonyMenuOptionDto> MenuOptions { get; init; } = new();
}

/// <summary>
/// Request to add one tenant Twilio number for one VoiceAgent or a DTMF menu.
/// </summary>
public sealed class InsertTelephonyPhoneNumberDto
{
    /// <summary>The E.164 number owned by the tenant's Twilio account. Max-20.</summary>
    [Required]
    [StringLength(20)]
    [JsonPropertyName("phoneNumber")]
    public string PhoneNumber { get; init; } = string.Empty;

    /// <summary>The VoiceAgent flow this number answers for, or null to present a menu.</summary>
    [JsonPropertyName("flowId")]
    public Guid? FlowId { get; init; }

    /// <summary>The greeting spoken before the menu options; empty for a single-agent number. Max-500.</summary>
    [StringLength(500)]
    [JsonPropertyName("welcomeMessage")]
    public string WelcomeMessage { get; init; } = string.Empty;

    /// <summary>The menu options; empty for a single-agent number.</summary>
    [JsonPropertyName("menuOptions")]
    public List<TelephonyMenuOptionDto> MenuOptions { get; init; } = new();
}

/// <summary>
/// Request to update one tenant phone number mapping or menu.
/// </summary>
public sealed class UpdateTelephonyPhoneNumberDto
{
    /// <summary>The phone number record ID.</summary>
    [RequiredGuid]
    [JsonPropertyName("id")]
    public Guid Id { get; init; }

    /// <summary>The E.164 number owned by the tenant's Twilio account. Max-20.</summary>
    [Required]
    [StringLength(20)]
    [JsonPropertyName("phoneNumber")]
    public string PhoneNumber { get; init; } = string.Empty;

    /// <summary>The VoiceAgent flow this number answers for, or null to present a menu.</summary>
    [JsonPropertyName("flowId")]
    public Guid? FlowId { get; init; }

    /// <summary>The greeting spoken before the menu options; empty for a single-agent number. Max-500.</summary>
    [StringLength(500)]
    [JsonPropertyName("welcomeMessage")]
    public string WelcomeMessage { get; init; } = string.Empty;

    /// <summary>The menu options; empty for a single-agent number.</summary>
    [JsonPropertyName("menuOptions")]
    public List<TelephonyMenuOptionDto> MenuOptions { get; init; } = new();
}

/// <summary>
/// Resolved inbound route for a dialed Twilio number.
/// </summary>
public sealed class InboundPhoneNumberDto
{
    /// <summary>The tenant that owns the dialed number.</summary>
    [JsonPropertyName("tenantId")]
    public Guid TenantId { get; init; }

    /// <summary>The single VoiceAgent flow, or null when the number presents a menu.</summary>
    [JsonPropertyName("flowId")]
    public Guid? FlowId { get; init; }

    /// <summary>The greeting spoken before the menu options, or empty when unset.</summary>
    [JsonPropertyName("welcomeMessage")]
    public string WelcomeMessage { get; init; } = string.Empty;

    /// <summary>The currently available menu options, ordered by digit.</summary>
    [JsonPropertyName("menuOptions")]
    public List<InboundMenuOptionDto> MenuOptions { get; init; } = new();
}

/// <summary>
/// One available menu option with the flow name spoken in the prompt.
/// </summary>
public sealed class InboundMenuOptionDto
{
    /// <summary>The one-digit DTMF code.</summary>
    [JsonPropertyName("digits")]
    public string Digits { get; init; } = string.Empty;

    /// <summary>The published VoiceAgent flow this option starts.</summary>
    [JsonPropertyName("flowId")]
    public Guid FlowId { get; init; }

    /// <summary>The flow name spoken in the menu prompt.</summary>
    [JsonPropertyName("flowName")]
    public string FlowName { get; init; } = string.Empty;
}

/// <summary>
/// Request to place an outbound phone call that runs a VoiceAgent.
/// </summary>
public sealed class InsertPhoneCallDto
{
    /// <summary>The published VoiceAgent flow to run.</summary>
    [RequiredGuid]
    [JsonPropertyName("flowId")]
    public Guid FlowId { get; init; }

    /// <summary>The E.164 number to call. Max-20.</summary>
    [Required]
    [StringLength(20)]
    [JsonPropertyName("toNumber")]
    public string ToNumber { get; init; } = string.Empty;

    /// <summary>Optional agent variable values supplied by the caller.</summary>
    [JsonPropertyName("variables")]
    public Dictionary<string, string>? Variables { get; init; }
}

/// <summary>
/// One started outbound phone call.
/// </summary>
public sealed class PhoneCallStartDto
{
    /// <summary>The Twilio call SID of the outbound leg.</summary>
    [JsonPropertyName("callSid")]
    public string CallSid { get; init; } = string.Empty;
}

/// <summary>
/// One started phone call that the media gateway joins as the caller.
/// </summary>
public sealed class PhoneCallSessionDto
{
    /// <summary>The voice conversation the call runs.</summary>
    [JsonPropertyName("conversationId")]
    public Guid ConversationId { get; init; }

    /// <summary>The LiveKit room the media gateway joins.</summary>
    [JsonPropertyName("roomName")]
    public string RoomName { get; init; } = string.Empty;

    /// <summary>The LiveKit identity the media gateway publishes as.</summary>
    [JsonPropertyName("callerIdentity")]
    public string CallerIdentity { get; init; } = string.Empty;
}

/// <summary>
/// Worker request that starts one escalation leg through Twilio.
/// </summary>
public sealed class InsertVoiceTransferDto
{
    /// <summary>The voice conversation the human joins.</summary>
    [RequiredGuid]
    [JsonPropertyName("conversationId")]
    public Guid ConversationId { get; init; }

    /// <summary>The LiveKit room the human joins. Max-200.</summary>
    [Required]
    [StringLength(200)]
    [JsonPropertyName("roomName")]
    public string RoomName { get; init; } = string.Empty;

    /// <summary>The LiveKit identity of the caller whose audio the gateway forwards. Max-100.</summary>
    [Required]
    [StringLength(100)]
    [JsonPropertyName("callerIdentity")]
    public string CallerIdentity { get; init; } = string.Empty;

    /// <summary>The selected escalation rule id. Max-64.</summary>
    [StringLength(64)]
    [JsonPropertyName("ruleId")]
    public string RuleId { get; init; } = string.Empty;

    /// <summary>The destination type: phone or sip. Max-16.</summary>
    [Required]
    [StringLength(16)]
    [JsonPropertyName("destinationType")]
    public string DestinationType { get; init; } = string.Empty;

    /// <summary>The E.164 number or the full sip: URI dialed by Twilio. Max-300.</summary>
    [Required]
    [StringLength(300)]
    [JsonPropertyName("destination")]
    public string Destination { get; init; } = string.Empty;

    /// <summary>The optional DTMF sequence sent after the destination answers. Max-32.</summary>
    [StringLength(32)]
    [JsonPropertyName("dtmf")]
    public string? Dtmf { get; init; }

    /// <summary>The short briefing spoken to the human before the accept prompt. Max-300.</summary>
    [StringLength(300)]
    [JsonPropertyName("summary")]
    public string Summary { get; init; } = string.Empty;
}

/// <summary>
/// One escalation start result. <c>code</c> is <c>dialing</c> on success.
/// </summary>
public sealed class VoiceTransferStartDto
{
    /// <summary>The outcome code.</summary>
    [JsonPropertyName("code")]
    public string Code { get; init; } = string.Empty;

    /// <summary>The token the Twilio webhooks and the media gateway verify.</summary>
    [JsonPropertyName("transferToken")]
    public string? TransferToken { get; init; }

    /// <summary>The escalation attempt the gateway joins the room as.</summary>
    [JsonPropertyName("transferId")]
    public string? TransferId { get; init; }

    /// <summary>The Twilio call SID of the human leg.</summary>
    [JsonPropertyName("callSid")]
    public string? CallSid { get; init; }
}

/// <summary>
/// Worker request that cancels the human leg.
/// </summary>
public sealed class DeleteVoiceTransferDto
{
    /// <summary>The voice conversation the human leg belongs to.</summary>
    [RequiredGuid]
    [JsonPropertyName("conversationId")]
    public Guid ConversationId { get; init; }

    /// <summary>The Twilio call SID returned when the transfer started. Max-64.</summary>
    [Required]
    [StringLength(64)]
    [JsonPropertyName("callSid")]
    public string CallSid { get; init; } = string.Empty;
}
