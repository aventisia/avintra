namespace AccountsAPIs.DTOs;

/// <summary>
/// Represents the emailed confirmation code required to start authenticator setup.
/// </summary>
public class TwoFactorSetupDto
{
    /// <summary>
    /// Gets or sets the primary key of the verification code database record.
    /// </summary>
    [RequiredGuid]
    public Guid VerificationCodeId { get; set; }

    /// <summary>
    /// Gets or sets the six-digit emailed confirmation code.
    /// </summary>
    [StringLength(255)]
    public required string SecretCode { get; set; }
}
