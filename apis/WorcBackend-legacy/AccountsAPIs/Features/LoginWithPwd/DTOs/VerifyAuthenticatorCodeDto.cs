namespace AccountsAPIs.DTOs;

/// <summary>
/// Represents a request to confirm an authenticator app sign-in challenge.
/// </summary>
public class VerifyAuthenticatorCodeDto
{
    /// <summary>
    /// Gets or sets the challenge token returned by the sign-in step.
    /// </summary>
    [StringLength(128)]
    public required string ChallengeId { get; set; }

    /// <summary>
    /// Gets or sets the six-digit code from the authenticator app.
    /// </summary>
    [StringLength(255)]
    public required string SecretCode { get; set; }
}
