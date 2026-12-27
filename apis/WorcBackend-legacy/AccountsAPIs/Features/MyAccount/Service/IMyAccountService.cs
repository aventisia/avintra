namespace AccountsAPIs.Services;

public interface IMyAccountService
{
    /// <summary>
    /// Gets user's current session without JWT to view latest user's info
    /// </summary>
    /// <returns>User's current session info without JWT</returns>
    Task<ServiceResponse<UserSessionDto>> GetMySessionAsync();

    /// <summary>
    /// Logs off from current session for current device
    /// </summary>
    Task<ServiceResponse<bool>> LogOffFromCurrentSessionAsync();

    /// <summary>
    /// Refreshes the user's session for the requested device.
    /// </summary>
    /// <returns>A task that represents the asynchronous operation. The task result contains the service response with the refreshed user session information.</returns>
    Task<ServiceResponse<UserSessionDto>> RefreshUserSessionAsync();

    /// <summary>
    /// Update user's passwrod after checking old password.
    /// </summary>
    /// <param name="pwdUpdateDto">The password update DTO.</param>
    /// <returns>A task that represents the asynchronous operation. The task result contains the service response indicating whether the password update was successful or not.</returns>
    Task<ServiceResponse<bool>> UpdatePwdAsync(PwdUpdateDto pwdUpdateDto);

    /// <summary>
    /// Gets user's active sessions to view latest user's info
    /// </summary>
    /// <returns>User's active session info without JWT</returns>
    Task<ServiceResponse<IEnumerable<ActiveSessionDto>>> GetAllActiveSessionsAsync();

    // <summary>
    /// Deletes an user account.
    /// </summary>
    /// <param name="id">The ID of the user  account to delete.</param>
    /// <returns>A task representing the asynchronous operation. The task result contains a <see cref="ServiceResponse{T}"/> indicating the success or failure of the operation.</returns>
    Task<ServiceResponse<bool>> DeleteUserAccountAsync(DeleteUserAccountDto deleteUserAccountDto);

    /// <summary>
    /// Update user's first and last name
    /// </summary>
    /// <param name="nameUpdateDto">the name update dto</param>
    /// <returns>A task that represents the asynchronous operation. The task result contains the service response indicating whether the name update was successful or not.</returns>
    Task<ServiceResponse<NameUpdateDto>> UpdateNameAsync(NameUpdateDto nameUpdateDto);

    /// <summary>
    /// Update user's email
    /// </summary>
    /// <param name="emailUpdateDto">the email update dto</param>
    /// <returns>A task that represents the asynchronous operation. The task result contains the service response indicating whether the email update was successful or not.</returns>
    Task<ServiceResponse<UserSessionDto>> UpdateEmailAsync(EmailUpdateDto emailUpdateDto);

    /// <summary>
    /// Gets the two-factor authentication status of the signed-in user's account.
    /// </summary>
    Task<ServiceResponse<TwoFactorStatusDto>> GetTwoFactorStatusAsync();

    /// <summary>
    /// Sends the emailed confirmation code required to start an authenticator app setup for the signed-in user.
    /// </summary>
    Task<ServiceResponse<CreatedVerificationCodeDto>> SendTwoFactorSetupEmailCodeAsync();

    /// <summary>
    /// Verifies the emailed confirmation code and starts an authenticator app setup for the signed-in user.
    /// </summary>
    /// <param name="twoFactorSetupDto">The emailed confirmation code.</param>
    Task<ServiceResponse<AuthenticatorSetupDto>> StartTwoFactorSetupAsync(TwoFactorSetupDto twoFactorSetupDto);

    /// <summary>
    /// Verifies the current authenticator code and starts a replacement setup for the signed-in user.
    /// </summary>
    /// <param name="twoFactorCodeDto">The current authenticator code.</param>
    Task<ServiceResponse<AuthenticatorSetupDto>> StartTwoFactorReplacementAsync(TwoFactorCodeDto twoFactorCodeDto);

    /// <summary>
    /// Confirms the pending authenticator setup or replacement for the signed-in user.
    /// </summary>
    /// <param name="twoFactorCodeDto">The code from the new authenticator app.</param>
    Task<ServiceResponse<bool>> ConfirmTwoFactorSetupAsync(TwoFactorCodeDto twoFactorCodeDto);

    /// <summary>
    /// Sends an emailed code for turning off two-factor authentication when no authenticator is enrolled.
    /// </summary>
    Task<ServiceResponse<CreatedVerificationCodeDto>> SendTwoFactorEmailCodeAsync();

    /// <summary>
    /// Turns off the signed-in user's two-factor authentication after verifying the supplied code.
    /// </summary>
    /// <param name="turnOffTwoFactorDto">The authenticator or emailed code.</param>
    Task<ServiceResponse<bool>> TurnOffTwoFactorAsync(TurnOffTwoFactorDto turnOffTwoFactorDto);

    /// <summary>
    /// Update user's profile details
    /// </summary>
    /// <param name="userProfileDto">the profile update dto</param>
    /// <returns>A task that represents the asynchronous operation. The task result contains the service response indicating whether the profile details update was successful or not.</returns>
    Task<ServiceResponse<UserProfileDto>> UpdateUserProfileAsync(UserProfileDto userProfileDto);

    /// <summary>
    /// get user profile information
    /// </summary>
    /// <returns> a profile info dto</returns>
    Task<ServiceResponse<UserProfileDto>> GetUserProfileAsync();

    /// <summary>
    /// get indie user billing address
    /// </summary>
    /// <returns> a UserBillingAddressDto</returns>
    Task<ServiceResponse<UserBillingAddressDto>> GetUserBillingAddressAsync();

    /// <summary>
    /// Update user's billing address details
    /// </summary>
    /// <param name="userTenantInfoDto">the billing address update dto</param>
    /// <returns>A task that represents the asynchronous operation. The task result contains the service response indicating whether the profile details update was successful or not.</returns>
    Task<ServiceResponse<UserBillingAddressDto>> UpdateUserBillingAddressAsync(UserBillingAddressDto userTenantInfoDto);

    /// <summary>
    /// Update user's account and make it deactivated
    /// </summary>
    /// <param name="deactivateUserAccountDto">the billing address update dto</param>
    /// <returns>A task that represents the asynchronous operation. The task result contains the service response indicating whether the profile details update was successful or not.</returns>
    Task<ServiceResponse<bool>> DeactivateAccountAsync(DeactivateUserAccountDto deactivateUserAccountDto);

    /// <summary>
    /// get the status of the account deactivation
    /// </summary>
    /// <returns>A task that represents the asynchronous operation. The task result contains the service response indicating whether the profile details update was successful or not.</returns>
    Task<ServiceResponse<DeactivationStatusDto>> GetDeactivationStatusAsync();

    // acccounts-api/me/update-2fa/
    // acccounts-api/me/update-notification-settings/
    // acccounts-api/me/terminate-session/


}