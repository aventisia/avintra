namespace AccountsAPIs.DTOs;

/// <summary>
/// Represents the setup material of a pending authenticator app enrollment.
/// </summary>
public class AuthenticatorSetupDto
{
    /// <summary>
    /// Gets or sets the base32 setup key for manual entry.
    /// </summary>
    public string SecretKey { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the otpauth URI encoded in the setup QR code.
    /// </summary>
    public string OtpauthUri { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the account label shown in the authenticator app.
    /// </summary>
    public string AccountLabel { get; set; } = string.Empty;
}
