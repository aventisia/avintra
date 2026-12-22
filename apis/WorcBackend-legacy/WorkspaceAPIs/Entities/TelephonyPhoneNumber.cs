namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents one tenant-owned Twilio phone number that answers for a single published
/// VoiceAgent flow, or presents a DTMF menu when the flow is null.
/// The Twilio account comes from the tenant telephony setting; this row stores no credential.
/// </summary>
[Table("run_TelephonyPhoneNumbers")]
public class TelephonyPhoneNumber : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the tenant that owns the number.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the E.164 number Twilio dials. Max-20.
    /// </summary>
    [Required]
    [MaxLength(20)]
    public required string PhoneNumber { get; set; }

    /// <summary>
    /// Gets or sets the VoiceAgent flow this number answers for, or null when the number
    /// presents a menu.
    /// </summary>
    public Guid? FlowId { get; set; }

    /// <summary>
    /// Gets or sets the greeting spoken before the menu options when a caller dials the number. Max-500.
    /// </summary>
    [MaxLength(500)]
    public string WelcomeMessage { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets whether the inbound voice webhook was applied to the number.
    /// </summary>
    public bool VoiceUrlApplied { get; set; }
}
