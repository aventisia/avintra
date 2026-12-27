namespace AccountsAPIs.DTOs;

/// <summary>
/// Represents a six-digit authenticator code for changing or confirming enrollment.
/// </summary>
public class TwoFactorCodeDto
{
    /// <summary>
    /// Gets or sets the six-digit code from the authenticator app.
    /// </summary>
    [StringLength(255)]
    public required string SecretCode { get; set; }
}
