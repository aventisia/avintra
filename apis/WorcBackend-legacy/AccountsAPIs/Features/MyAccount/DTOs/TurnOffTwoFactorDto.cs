namespace AccountsAPIs.DTOs;

/// <summary>
/// Represents the code confirming a request to turn off two-factor authentication.
/// </summary>
public class TurnOffTwoFactorDto
{
    /// <summary>
    /// Gets or sets the current authenticator code or emailed code.
    /// </summary>
    [StringLength(255)]
    public required string SecretCode { get; set; }

    /// <summary>
    /// Gets or sets the emailed code record id, when no authenticator is enrolled.
    /// </summary>
    public Guid? VerificationCodeId { get; set; }
}
