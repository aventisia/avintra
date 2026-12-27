namespace AccountsAPIs.Controllers;

[Route("me"), ApiController, Authorize]
public class MyAccountController(
    IAuthService authService,
    IMyAccountService myAccountService) : BaseApiController
{
    private readonly IAuthService _authService = authService;
    private readonly IMyAccountService _myAccountService = myAccountService;

    // Gets user's current session to view latest user's info
    [HttpGet("my-session")]
    public async Task<ActionResult<ServiceResponse<UserSessionDto>>> GetMySession()
    {
        return ResultHelper(await _myAccountService.GetMySessionAsync());
    }

    // Refreshes user session (tokens).
    [AllowAnonymous]
    [HttpPut("refresh-session")]
    public async Task<ActionResult<ServiceResponse<UserSessionDto>>> RefreshSession()
    {
        return ResultHelper(await _myAccountService.RefreshUserSessionAsync());
    }

    // Update user's passwrod after checking old password.
    [HttpPost("update-pwd")]
    public async Task<ActionResult<ServiceResponse<bool>>> UpdatePwd([FromBody] PwdUpdateDto pwdUpdateDto)
    {
        return ResultHelper(await _myAccountService.UpdatePwdAsync(pwdUpdateDto));
    }

    // Logs off from current session for current device
    [HttpPut("logoff")]
    public async Task<ActionResult<ServiceResponse<bool>>> LogOffFromCurrentSession()
    {
        return ResultHelper(await _myAccountService.LogOffFromCurrentSessionAsync());
    }

    // Logoff from sessions basis sessionIds (request is from MyAcccount)
    [HttpPost("terminate-sessions")]
    public async Task<ActionResult<ServiceResponse<bool>>> TerminateUserSelectedSessions([FromBody] TerminateSessionDto terminateSessionDto)
    {
        // Get userId
        var userId = Guid.Parse(this.User.FindFirst("uid")?.Value ?? Guid.Empty.ToString());

        // Get username
        var username = this.User.FindFirst("uname")?.Value ?? "Unknown";

        // Terminate sessions
        var result = await _authService.TerminateUserSessionsAsync(
            userId,
            username,
            terminateSessionDto.HowSessionEnded,
            terminateSessionDto.SessionIdList);

        // Return
        return ResultHelper(result);
    }

    //Update first and last name of the user (request is from MyAcccount)    
    [HttpPost("update-name")]
    public async Task<ActionResult<ServiceResponse<NameUpdateDto>>> UpdateName([FromBody] NameUpdateDto nameUpdateDto)
    {
        return ResultHelper(await _myAccountService.UpdateNameAsync(nameUpdateDto));
    }

    //Update email of the user (request is from MyAcccount) -------Endpoint not tested, should be tested while deployement
    [HttpPost("update-email")]
    public async Task<ActionResult<ServiceResponse<UserSessionDto>>> UpdateEmail([FromBody] EmailUpdateDto emailUpdateDto)
    {
        return ResultHelper(await _myAccountService.UpdateEmailAsync(emailUpdateDto));
    }

    /// <summary>
    /// Gets the two-factor authentication status for the signed-in user.
    /// </summary>
    [HttpGet("2fa-status")]
    public async Task<ActionResult<ServiceResponse<TwoFactorStatusDto>>> GetTwoFactorStatus()
    {
        return ResultHelper(await _myAccountService.GetTwoFactorStatusAsync());
    }

    /// <summary>
    /// Sends the emailed confirmation code required to start an authenticator app setup for the signed-in user.
    /// </summary>
    [HttpPost("two-factor/setup/email-code")]
    public async Task<ActionResult<ServiceResponse<CreatedVerificationCodeDto>>> SendTwoFactorSetupEmailCode()
    {
        return ResultHelper(await _myAccountService.SendTwoFactorSetupEmailCodeAsync());
    }

    /// <summary>
    /// Verifies the emailed confirmation code and starts an authenticator app setup for the signed-in user.
    /// </summary>
    [HttpPost("two-factor/setup")]
    public async Task<ActionResult<ServiceResponse<AuthenticatorSetupDto>>> StartTwoFactorSetup([FromBody] TwoFactorSetupDto twoFactorSetupDto)
    {
        return ResultHelper(await _myAccountService.StartTwoFactorSetupAsync(twoFactorSetupDto));
    }

    /// <summary>
    /// Verifies the current authenticator code and starts a replacement setup.
    /// </summary>
    [HttpPost("two-factor/replace")]
    public async Task<ActionResult<ServiceResponse<AuthenticatorSetupDto>>> StartTwoFactorReplacement([FromBody] TwoFactorCodeDto twoFactorCodeDto)
    {
        return ResultHelper(await _myAccountService.StartTwoFactorReplacementAsync(twoFactorCodeDto));
    }

    /// <summary>
    /// Confirms the pending authenticator setup or replacement.
    /// </summary>
    [HttpPost("two-factor/confirm")]
    public async Task<ActionResult<ServiceResponse<bool>>> ConfirmTwoFactorSetup([FromBody] TwoFactorCodeDto twoFactorCodeDto)
    {
        return ResultHelper(await _myAccountService.ConfirmTwoFactorSetupAsync(twoFactorCodeDto));
    }

    /// <summary>
    /// Sends an emailed code for turning off two-factor authentication.
    /// </summary>
    [HttpPost("two-factor/email-code")]
    public async Task<ActionResult<ServiceResponse<CreatedVerificationCodeDto>>> SendTwoFactorEmailCode()
    {
        return ResultHelper(await _myAccountService.SendTwoFactorEmailCodeAsync());
    }

    /// <summary>
    /// Turns off two-factor authentication after verifying the supplied code.
    /// </summary>
    [HttpPost("two-factor/turn-off")]
    public async Task<ActionResult<ServiceResponse<bool>>> TurnOffTwoFactor([FromBody] TurnOffTwoFactorDto turnOffTwoFactorDto)
    {
        return ResultHelper(await _myAccountService.TurnOffTwoFactorAsync(turnOffTwoFactorDto));
    }
    // Gets user's active sessions to view latest user's info
    [HttpGet("active-sessions")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<ActiveSessionDto>>>> GetAllActiveSession()
    {
        return ResultHelper(await _myAccountService.GetAllActiveSessionsAsync());
    }

    // Deletes an user account.
    [HttpDelete("delete-account")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteUserAccount(DeleteUserAccountDto deleteUserAccountDto)
    {
        return ResultHelper(await _myAccountService.DeleteUserAccountAsync(deleteUserAccountDto));
    }

    // acccounts-api/me/update-profile/
    [HttpPut("update-profile")]
    public async Task<ActionResult<ServiceResponse<UserProfileDto>>> UpdateUserProfile(UserProfileDto userProfileDto)
    {
        return ResultHelper(await _myAccountService.UpdateUserProfileAsync(userProfileDto));
    }

    // acccounts-api/me/update-profile/
    [HttpGet("profile")]
    public async Task<ActionResult<ServiceResponse<UserProfileDto>>> GetUserProfile()
    {
        return ResultHelper(await _myAccountService.GetUserProfileAsync());
    }

    [HttpPut("update-billing-address")]
    public async Task<ActionResult<ServiceResponse<UserBillingAddressDto>>> UpdateUserBillingAddress(UserBillingAddressDto userTenantInfoDto)
    {
        return ResultHelper(await _myAccountService.UpdateUserBillingAddressAsync(userTenantInfoDto));
    }

    [HttpGet("billing-address")]
    public async Task<ActionResult<ServiceResponse<UserBillingAddressDto>>> GetUserBillingAddress()
    {
        return ResultHelper(await _myAccountService.GetUserBillingAddressAsync());
    }

    [HttpPost("deactivate")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeactivateAccount([FromBody] DeactivateUserAccountDto deactivateUserAccountDto)
    {
        return ResultHelper(await _myAccountService.DeactivateAccountAsync(deactivateUserAccountDto));
    }

    [HttpGet("deactivation-status")]
    public async Task<ActionResult<ServiceResponse<DeactivationStatusDto>>> GetDeactivationStatus()
    {
        return ResultHelper(await _myAccountService.GetDeactivationStatusAsync());
    }
    // acccounts-api/me/update-2fa/
    // acccounts-api/me/update-notification-settings/
}