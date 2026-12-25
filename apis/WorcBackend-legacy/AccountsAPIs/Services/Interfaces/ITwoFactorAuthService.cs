namespace AccountsAPIs.Services;

/// <summary>
/// Owns authenticator app enrollment, active-key verification and two-factor sign-in challenges.
/// </summary>
public interface ITwoFactorAuthService
{
    /// <summary>
    /// Checks whether the user has an enrolled authenticator app without creating a key.
    /// </summary>
    Task<bool> HasActiveAuthenticatorAsync(AccountUser user);

    /// <summary>
    /// Checks whether the user's workspace requires two-factor authentication.
    /// </summary>
    Task<bool> WorkspaceRequiresTwoFactorAsync(AccountUser user);

    /// <summary>
    /// Sends the one-time email confirmation code required to start an authenticator app setup.
    /// </summary>
    Task<ServiceResponse<CreatedVerificationCodeDto>> SendSetupEmailCodeAsync(AccountUser user);

    /// <summary>
    /// Verifies the emailed setup confirmation code and starts an authenticator app setup.
    /// </summary>
    Task<ServiceResponse<AuthenticatorSetupDto>> StartSetupAsync(AccountUser user, Guid verificationCodeId, string code);

    /// <summary>
    /// Verifies the current authenticator code and starts a replacement setup that keeps the old authenticator active.
    /// </summary>
    Task<ServiceResponse<AuthenticatorSetupDto>> StartReplacementAsync(AccountUser user, string currentCode);

    /// <summary>
    /// Confirms the pending authenticator setup or replacement and makes it the active authenticator.
    /// </summary>
    Task<ServiceResponse<bool>> ConfirmSetupAsync(AccountUser user, string code);

    /// <summary>
    /// Turns off account two-factor authentication after verifying an authenticator or emailed code.
    /// </summary>
    Task<ServiceResponse<bool>> TurnOffAsync(AccountUser user, string code, Guid? verificationCodeId);

    /// <summary>
    /// Verifies an emailed verification code while applying the shared account lockout and per-code attempt limits.
    /// </summary>
    Task<ServiceResponse<bool>> VerifyEmailCodeAttemptAsync(Guid userId, VerificationCode? verificationCode, string code, string invalidMessage);

    /// <summary>
    /// Removes the enrolled authenticator and any pending setup without changing the account switch.
    /// </summary>
    Task<bool> RemoveAuthenticatorAsync(AccountUser user);

    /// <summary>
    /// Runs an account update while holding the per-user lock shared with enrollment and removal.
    /// </summary>
    Task<T> RunWithUserLockAsync<T>(Guid userId, Func<Task<T>> action);

    /// <summary>
    /// Creates the two-factor challenge for a successful password sign-in.
    /// </summary>
    Task<ServiceResponse<TwoFactorChallengeDto>> CreatePasswordChallengeAsync(AccountUser user);

    /// <summary>
    /// Creates the two-factor challenge for a resolved social sign-in.
    /// </summary>
    Task<ServiceResponse<TwoFactorChallengeDto>> CreateSocialChallengeAsync(AccountUser user);

    /// <summary>
    /// Verifies an authenticator code against the challenge and returns the signed-in user.
    /// </summary>
    Task<ServiceResponse<AccountUser>> VerifyAuthenticatorChallengeAsync(string challengeId, string code);

    /// <summary>
    /// Issues a fresh emailed two-factor code for an open challenge and switches it to the email method.
    /// </summary>
    Task<ServiceResponse<TwoFactorChallengeDto>> SendEmailFallbackAsync(string challengeId);

    /// <summary>
    /// Clears the open challenge once an emailed two-factor code has been verified.
    /// </summary>
    Task RemoveEmailChallengeByVerificationCodeAsync(Guid verificationCodeId);
}
