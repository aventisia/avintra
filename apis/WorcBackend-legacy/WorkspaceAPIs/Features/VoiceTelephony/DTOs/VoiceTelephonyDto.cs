namespace WorkspaceAPIs.Features.VoiceTelephony.DTOs;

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
