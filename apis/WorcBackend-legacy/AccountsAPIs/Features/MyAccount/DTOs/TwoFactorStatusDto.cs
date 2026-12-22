namespace AccountsAPIs.DTOs;

/// <summary>
/// Represents the two-factor authentication state of the signed-in user's account.
/// </summary>
public class TwoFactorStatusDto
{
    /// <summary>
    /// Gets or sets a value indicating whether two-factor authentication is on for the account.
    /// </summary>
    public bool TwoFactorEnabled { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether the workspace requires two-factor authentication.
    /// </summary>
    public bool WorkspaceRequiresTwoFactor { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether an authenticator app is enrolled.
    /// </summary>
    public bool AuthenticatorEnrolled { get; set; }
}
