namespace AccountsAPIs.DTOs;

/// <summary>
/// Represents the next step of a two-factor sign-in challenge.
/// </summary>
public class TwoFactorChallengeDto
{
    /// <summary>
    /// Gets or sets how the code is delivered.
    /// </summary>
    public TwoFactorMethodEnum Method { get; set; }

    /// <summary>
    /// Gets or sets the account email the sign-in belongs to.
    /// </summary>
    public string Email { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the token binding the challenge to the successful sign-in step.
    /// </summary>
    public string ChallengeId { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the emailed code record id, when the challenge uses an email code.
    /// </summary>
    public Guid? VerificationCodeId { get; set; }

    /// <summary>
    /// Gets or sets the verification code request type of the challenge.
    /// </summary>
    public VerificationCodeRequestTypesEnum RequestType { get; set; } = VerificationCodeRequestTypesEnum.TwoFA;
}
