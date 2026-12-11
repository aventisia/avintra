namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents one DTMF option on a tenant phone number that presents a voice agent menu.
/// The option stores the flow ID; the latest published version is resolved at call time.
/// </summary>
[Table("run_TelephonyMenuOptions")]
public class TelephonyMenuOption : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the tenant that owns the phone number.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the phone number record this option belongs to.
    /// </summary>
    public Guid PhoneNumberId { get; set; }

    /// <summary>
    /// Gets or sets the one-digit DTMF code the caller presses. Max-1.
    /// </summary>
    [MaxLength(1)]
    public required string Digits { get; set; }

    /// <summary>
    /// Gets or sets the VoiceAgent flow this option starts.
    /// </summary>
    public Guid FlowId { get; set; }
}
