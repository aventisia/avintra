namespace AccountsAPIs.Controllers;

[Route("auth")]
[ApiController]
public class LoginWithPwdController : BaseApiController
{
    private readonly ILoginWithPwdService _loginWithPwdService;
    private readonly IAuthService _authService;
    private readonly ITwoFactorAuthService _twoFactorAuthService;

    public LoginWithPwdController(
        ILoginWithPwdService loginWithPwdService,
        IAuthService authService,
        ITwoFactorAuthService twoFactorAuthService)
    {
        _loginWithPwdService = loginWithPwdService;
        _authService = authService;
        _twoFactorAuthService = twoFactorAuthService;
    }

    // Authenticates an individual or tenant's user using the provided username and password.
    [HttpPost("login")]
    public async Task<ActionResult<ServiceResponse<UserSessionDto>>> AuthenticateUser([FromBody] PwdLoginDto pwdLoginDto)
    {
        // Authenticate user
        var authenticateUserResult = await _loginWithPwdService.AuthenticateUserAsync(pwdLoginDto);

        // Bad request
        if (authenticateUserResult.StatusCode == 400)
            return PlainTextError(400, authenticateUserResult.Message);

        // User is unautherized
        if (authenticateUserResult.StatusCode == 401)
            return PlainTextError(401, authenticateUserResult.Message);

        // Return here if Password has expired
        if (authenticateUserResult.Message.Contains("Your password has been expired"))
        {
            authenticateUserResult.Data = null;
            return ResultHelper(authenticateUserResult);
        }

        // TwoFA is enabled
        if (authenticateUserResult.Message.Contains("TwoFA is enabled"))
        {
            if (authenticateUserResult.Data == null)
                return PlainTextError(401, "Failed to start two-factor verification");

            var createChallengeResult = await _twoFactorAuthService.CreatePasswordChallengeAsync(authenticateUserResult.Data);
            if (createChallengeResult.StatusCode != 200 || createChallengeResult.Data == null)
                return PlainTextError(createChallengeResult.StatusCode, createChallengeResult.Message);

            // IMPORTANT NOTE: Replacing the message with "TwoFA is enabled" as it has to match on client side
            createChallengeResult.Message = "TwoFA is enabled";
            return ResultHelper(createChallengeResult);
        }

        if (authenticateUserResult.StatusCode != 200 || authenticateUserResult.Data == null)
            return PlainTextError(authenticateUserResult.StatusCode, authenticateUserResult.Message);

        // Delete expired sessions
        var terminateUserExpiredSessionsResult = await _authService.TerminateUserSessionsAsync(
            authenticateUserResult.Data.Id,
            authenticateUserResult.Data.UserName,
            TerminateSessionReasonsEnum.SessionHasExpired);

        // Delete-ExpiredSessions job failed
        if (terminateUserExpiredSessionsResult.StatusCode != 200)
            return ResultHelper(terminateUserExpiredSessionsResult);

        // Create UserSessionDto
        var createUserSessionResult = await _authService.CreateUserSessionAsync(authenticateUserResult.Data);

        // Returns UserSessionDto
        return ResultHelper(createUserSessionResult);
    }

    // Checks the Two-Factor Authentication (2FA) verification code for the provided username.
    [HttpPost("verify-2fa-code")]
    public async Task<ActionResult<ServiceResponse<UserSessionDto>>> CheckTwoFAVerificationCode([FromBody] CheckVerificationCodeDto checkVerificationCodeDto)
    {
        // Authenticate user
        var authenticateUserResult = await _loginWithPwdService.CheckTwoFAVerificationCodeAsync(
            checkVerificationCodeDto);

        // Bad request
        if (authenticateUserResult.StatusCode == 400)
            return PlainTextError(400, authenticateUserResult.Message);

        // User is unautherized
        if (authenticateUserResult.StatusCode == 401)
            return PlainTextError(401, authenticateUserResult.Message);

        // Delete expired sessions
        var terminateUserExpiredSessionsResult = await _authService.TerminateUserSessionsAsync(
            authenticateUserResult.Data.Id,
            authenticateUserResult.Data.UserName,
            TerminateSessionReasonsEnum.SessionHasExpired);

        // Delete-ExpiredSessions job failed
        if (terminateUserExpiredSessionsResult.StatusCode != 200)
            return ResultHelper(terminateUserExpiredSessionsResult);

        await _twoFactorAuthService.RemoveEmailChallengeByVerificationCodeAsync(checkVerificationCodeDto.VerificationCodeId);

        // Create UserSessionDto
        var userSessionDto = await _authService.CreateUserSessionAsync(authenticateUserResult.Data);

        // Returns UserSessionDto
        return ResultHelper(userSessionDto);
    }

    /// <summary>
    /// Checks the six-digit code from the enrolled authenticator app for an open sign-in challenge.
    /// </summary>
    [HttpPost("verify-authenticator-code")]
    public async Task<ActionResult<ServiceResponse<UserSessionDto>>> VerifyAuthenticatorCode([FromBody] VerifyAuthenticatorCodeDto verifyAuthenticatorCodeDto)
    {
        var authenticateUserResult = await _twoFactorAuthService.VerifyAuthenticatorChallengeAsync(
            verifyAuthenticatorCodeDto.ChallengeId,
            verifyAuthenticatorCodeDto.SecretCode);

        if (authenticateUserResult.StatusCode != 200 || authenticateUserResult.Data == null)
            return PlainTextError(authenticateUserResult.StatusCode, authenticateUserResult.Message);

        var terminateUserExpiredSessionsResult = await _authService.TerminateUserSessionsAsync(
            authenticateUserResult.Data.Id,
            authenticateUserResult.Data.UserName,
            TerminateSessionReasonsEnum.SessionHasExpired);

        if (terminateUserExpiredSessionsResult.StatusCode != 200)
            return ResultHelper(terminateUserExpiredSessionsResult);

        var userSessionDto = await _authService.CreateUserSessionAsync(authenticateUserResult.Data);
        return ResultHelper(userSessionDto);
    }

    /// <summary>
    /// Switches an open two-factor challenge to email and sends a fresh six-digit email code.
    /// </summary>
    [HttpPost("two-factor/email-fallback")]
    public async Task<ActionResult<ServiceResponse<TwoFactorChallengeDto>>> SendTwoFactorEmailFallback([FromBody] TwoFactorEmailFallbackDto twoFactorEmailFallbackDto)
    {
        var fallbackResult = await _twoFactorAuthService.SendEmailFallbackAsync(twoFactorEmailFallbackDto.ChallengeId);
        return ResultHelper(fallbackResult);
    }
}