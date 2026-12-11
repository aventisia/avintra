namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents the tenant-wide Twilio telephony values every VoiceAgent escalates through.
/// The credential ID points at a Twilio vault entry; the secret itself never leaves the vault.
/// </summary>
[Table("run_TenantTelephonySettings")]
public class TenantTelephonySetting : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the tenant that owns the telephony configuration.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the Twilio vault credential holding the Account SID and Auth Token.
    /// </summary>
    public Guid TwilioCredentialId { get; set; }

    /// <summary>
    /// Gets or sets the E.164 caller ID presented on phone escalation. Max-20.
    /// </summary>
    [MaxLength(20)]
    public string CallerIdNumber { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the default Twilio SIP domain for SIP escalation. Max-200.
    /// </summary>
    [MaxLength(200)]
    public string SipDomain { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the E.164 number presented as From on SIP escalation calls. Max-20.
    /// </summary>
    [MaxLength(20)]
    public string SipFromNumber { get; set; } = string.Empty;
}
