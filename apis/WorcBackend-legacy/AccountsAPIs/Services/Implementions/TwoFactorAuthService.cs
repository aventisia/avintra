using System.Collections.Concurrent;
using System.Globalization;
using Microsoft.Extensions.Caching.Distributed;

namespace AccountsAPIs.Services;

public class TwoFactorAuthService : ITwoFactorAuthService
{
    // IMPORTANT NOTE: pending setups, sign-in challenges, replay state and failure counts live in IDistributedCache (in-process memory), so the supported topology is one AccountsAPIs replica or sticky sessions, like the social challenges.
    private const string TwoFactorLoginProvider = "AccountsAPIs";
    private const string AuthenticatorKeyTokenName = "AuthenticatorKey";
    private const string ChallengeCachePrefix = "2fa-challenge:";
    private const string ChallengeCodeCachePrefix = "2fa-challenge-code:";
    private const string PendingSetupCachePrefix = "2fa-pending:";
    private const string ReplayCachePrefix = "2fa-replay:";
    private const string FailureCachePrefix = "2fa-failures:";
    private const string CodeAttemptsCachePrefix = "2fa-code-attempts:";
    private const string LockoutMessage = "Too many failed attempts. Please try again later.";
    private const string VerificationFailedMessage = "Failed to verify code. Please try again";
    private const string AuthenticatorIssuer = "Avintra";
    private const int MaxChallengeFailedAttempts = 5;
    private const int MaxAccountFailedAttempts = 5;
    private const int MaxEmailCodeFailedAttempts = 5;
    private static readonly TimeSpan PendingSetupTtl = TimeSpan.FromMinutes(10);
    private static readonly TimeSpan ReplayStateTtl = TimeSpan.FromMinutes(2);
    private static readonly KeyedAsyncLock ChallengeLocks = new();
    private static readonly KeyedAsyncLock UserLocks = new();
    private static readonly AsyncLocal<HashSet<Guid>?> HeldUserLocks = new();

    private readonly UserManager<AccountUser> _userManager;
    private readonly IDistributedCache _cache;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IAuthService _authService;
    private readonly IAuthHelperService _authHelperService;
    private readonly AccountsDbContext _accountsDbContext;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ILogger<TwoFactorAuthService> _logger;

    public TwoFactorAuthService(
        UserManager<AccountUser> userManager,
        IDistributedCache cache,
        IUnitOfWork unitOfWork,
        IAuthService authService,
        IAuthHelperService authHelperService,
        AccountsDbContext accountsDbContext,
        EnvironmentConfig environmentConfig,
        ILogger<TwoFactorAuthService> logger)
    {
        _userManager = userManager;
        _cache = cache;
        _unitOfWork = unitOfWork;
        _authService = authService;
        _authHelperService = authHelperService;
        _accountsDbContext = accountsDbContext;
        _environmentConfig = environmentConfig;
        _logger = logger;
    }

    private TimeSpan SignInChallengeTtl => TimeSpan.FromMinutes(Math.Max(_environmentConfig.OtpValidityInMinutes, 1));

    private TimeSpan AccountLockoutDuration => TimeSpan.FromMinutes(Math.Max(_environmentConfig.DefaultLockoutTimeSpanInMinutes, 1));

    private TimeSpan EmailCodeAttemptsTtl => TimeSpan.FromMinutes(Math.Max(_environmentConfig.OtpValidityInMinutes, 1));

    private string Issuer => string.IsNullOrWhiteSpace(_environmentConfig.BrandingAppName)
        ? AuthenticatorIssuer
        : _environmentConfig.BrandingAppName;

    public async Task<bool> HasActiveAuthenticatorAsync(AccountUser user)
    {
        var key = await _userManager.GetAuthenticationTokenAsync(user, TwoFactorLoginProvider, AuthenticatorKeyTokenName);
        return !string.IsNullOrWhiteSpace(key);
    }

    public async Task<bool> WorkspaceRequiresTwoFactorAsync(AccountUser user)
    {
        if (user.Tenant != null)
            return user.Tenant.IsTwoFAEnabled;

        if (user.TenantId == null)
            return false;

        var tenant = await _unitOfWork.TenantRepo
            .GetByConditionAsync(t => t.Id == user.TenantId)
            .AsNoTracking()
            .FirstOrDefaultAsync();

        return tenant?.IsTwoFAEnabled == true;
    }

    public async Task<ServiceResponse<CreatedVerificationCodeDto>> SendSetupEmailCodeAsync(AccountUser user)
    {
        var serviceResponse = ServiceResponse<CreatedVerificationCodeDto>.Create("Failed to send setup code", 500);

        try
        {
            return await RunWithUserLockAsync(user.Id, async () =>
            {
                if (await HasActiveAuthenticatorAsync(user))
                    return serviceResponse.Update("An authenticator is already enrolled", 400);

                var email = user.Email ?? user.UserName;
                if (string.IsNullOrWhiteSpace(email))
                    return serviceResponse.Update("Account email is missing", 400);

                var result = await _authService.CreateVerificationCodeAsync(new CreateVerificationCodeDto
                {
                    Email = email,
                    RequestType = VerificationCodeRequestTypesEnum.TwoFactorSetup
                });

                return serviceResponse.Update(result.Message ?? "Failed to send setup code", result.StatusCode, result.Data);
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to send authenticator setup code.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<AuthenticatorSetupDto>> StartSetupAsync(AccountUser user, Guid verificationCodeId, string code)
    {
        var serviceResponse = ServiceResponse<AuthenticatorSetupDto>.Create("Failed to start authenticator setup", 500);

        try
        {
            return await RunWithUserLockAsync(user.Id, async () =>
            {
                if (await HasActiveAuthenticatorAsync(user))
                    return serviceResponse.Update("An authenticator is already enrolled", 409);

                var email = user.Email ?? user.UserName;
                if (string.IsNullOrWhiteSpace(email))
                    return serviceResponse.Update("Account email is missing", 400);

                var verificationCode = await _unitOfWork.VerificationCodeRepo
                    .GetByConditionAsync(w =>
                        w.Id == verificationCodeId &&
                        w.RequestType == VerificationCodeRequestTypesEnum.TwoFactorSetup &&
                        (w.Email == email || w.Email == user.UserName))
                    .SingleOrDefaultAsync();

                var verificationResult = await ValidateEmailCodeAttemptAsync(
                    user.Id, verificationCode, code, "Authenticator setup has expired. Please start again");
                if (verificationResult.StatusCode != 200)
                    return serviceResponse.Update(verificationResult.Message, verificationResult.StatusCode);

                if (!await DeleteVerificationCodeAsync(verificationCode!.Id))
                    return serviceResponse.Update("Failed to update two-factor authentication", 500);

                var secretKey = TotpHelpers.GenerateKey();
                await StorePendingSetupAsync(user.Id, secretKey);

                return serviceResponse.Update("Authenticator setup started", 200, BuildSetupDto(user, secretKey));
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to start authenticator setup.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<AuthenticatorSetupDto>> StartReplacementAsync(AccountUser user, string currentCode)
    {
        var serviceResponse = ServiceResponse<AuthenticatorSetupDto>.Create("Failed to start authenticator replacement", 500);

        try
        {
            return await RunWithUserLockAsync(user.Id, async () =>
            {
                var activeKey = await GetActiveAuthenticatorKeyAsync(user);
                if (string.IsNullOrWhiteSpace(activeKey))
                    return serviceResponse.Update("No authenticator is enrolled", 400);

                var verificationResult = await VerifyTotpAsync(user.Id, activeKey, currentCode);
                if (verificationResult.StatusCode != 200)
                    return serviceResponse.Update(verificationResult.Message ?? VerificationFailedMessage, 400);

                var secretKey = TotpHelpers.GenerateKey();
                await StorePendingSetupAsync(user.Id, secretKey);

                return serviceResponse.Update("Authenticator setup started", 200, BuildSetupDto(user, secretKey));
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to start authenticator replacement.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> ConfirmSetupAsync(AccountUser user, string code)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to confirm authenticator setup", 500);

        try
        {
            return await RunWithUserLockAsync(user.Id, async () =>
            {
                var pendingKey = await _cache.GetStringAsync(PendingSetupCacheKey(user.Id));
                if (string.IsNullOrWhiteSpace(pendingKey))
                    return serviceResponse.Update("Authenticator setup has expired. Please start again", 400);

                var verificationResult = await VerifyTotpAsync(user.Id, pendingKey, code);
                if (verificationResult.StatusCode != 200)
                    return serviceResponse.Update(verificationResult.Message ?? VerificationFailedMessage, 400);

                var previousEnabled = user.TwoFactorEnabled;
                var previousKey = await GetActiveAuthenticatorKeyAsync(user);
                var setTokenResult = await _userManager.SetAuthenticationTokenAsync(
                    user, TwoFactorLoginProvider, AuthenticatorKeyTokenName, pendingKey);
                if (!setTokenResult.Succeeded)
                    return serviceResponse.Update("Failed to update two-factor authentication", 500);

                user.TwoFactorEnabled = true;
                var updateResult = await _userManager.UpdateAsync(user);
                if (!updateResult.Succeeded)
                {
                    user.TwoFactorEnabled = previousEnabled;
                    // IMPORTANT NOTE: keep the previously active authenticator working when the account update fails.
                    if (string.IsNullOrWhiteSpace(previousKey))
                        await _userManager.RemoveAuthenticationTokenAsync(user, TwoFactorLoginProvider, AuthenticatorKeyTokenName);
                    else
                        await _userManager.SetAuthenticationTokenAsync(user, TwoFactorLoginProvider, AuthenticatorKeyTokenName, previousKey);
                    return serviceResponse.Update("Failed to update two-factor authentication", 500);
                }

                await _cache.RemoveAsync(PendingSetupCacheKey(user.Id));
                return serviceResponse.Update("Authenticator enrolled", 200, true);
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to confirm authenticator setup.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> TurnOffAsync(AccountUser user, string code, Guid? verificationCodeId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to turn off two-factor authentication", 500);

        try
        {
            return await RunWithUserLockAsync(user.Id, async () =>
            {
                if (await WorkspaceRequiresTwoFactorAsync(user))
                    return serviceResponse.Update("Two-factor authentication is required by your workspace", 400);

                var activeKey = await GetActiveAuthenticatorKeyAsync(user);
                VerificationCode? emailCode = null;
                if (string.IsNullOrWhiteSpace(activeKey))
                {
                    emailCode = await GetTurnOffEmailCodeAsync(user, verificationCodeId);
                    var verificationResult = await ValidateEmailCodeAttemptAsync(
                        user.Id, emailCode, code, VerificationFailedMessage);
                    if (verificationResult.StatusCode != 200)
                        return serviceResponse.Update(verificationResult.Message, verificationResult.StatusCode);
                }
                else
                {
                    var verificationResult = await VerifyTotpAsync(user.Id, activeKey, code);
                    if (verificationResult.StatusCode != 200)
                        return serviceResponse.Update(verificationResult.Message ?? VerificationFailedMessage, 400);
                }

                var previousEnabled = user.TwoFactorEnabled;
                var removeTokenResult = await _userManager.RemoveAuthenticationTokenAsync(
                    user, TwoFactorLoginProvider, AuthenticatorKeyTokenName);
                if (!removeTokenResult.Succeeded)
                    return serviceResponse;

                user.TwoFactorEnabled = false;
                var updateResult = await _userManager.UpdateAsync(user);
                if (!updateResult.Succeeded)
                {
                    user.TwoFactorEnabled = previousEnabled;
                    // IMPORTANT NOTE: restore the active authenticator when the account update fails.
                    if (string.IsNullOrWhiteSpace(activeKey))
                        await _userManager.UpdateAsync(user);
                    else
                        await _userManager.SetAuthenticationTokenAsync(user, TwoFactorLoginProvider, AuthenticatorKeyTokenName, activeKey);
                    return serviceResponse;
                }

                await _cache.RemoveAsync(PendingSetupCacheKey(user.Id));
                if (emailCode != null)
                {
                    _unitOfWork.VerificationCodeRepo.Delete(emailCode);
                    await _unitOfWork.SaveAsync();
                }

                return serviceResponse.Update("Two-factor authentication turned off", 200, true);
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to turn off two-factor authentication.");
            return serviceResponse;
        }
    }

    public Task<ServiceResponse<bool>> VerifyEmailCodeAttemptAsync(Guid userId, VerificationCode? verificationCode, string code, string invalidMessage) =>
        RunWithUserLockAsync(userId, () => ValidateEmailCodeAttemptAsync(userId, verificationCode, code, invalidMessage));

    public Task<bool> RemoveAuthenticatorAsync(AccountUser user) =>
        RunWithUserLockAsync(user.Id, async () =>
        {
            var removeResult = await _userManager.RemoveAuthenticationTokenAsync(
                user, TwoFactorLoginProvider, AuthenticatorKeyTokenName);
            if (!removeResult.Succeeded)
                return false;

            await _cache.RemoveAsync(PendingSetupCacheKey(user.Id));
            return true;
        });

    public async Task<T> RunWithUserLockAsync<T>(Guid userId, Func<Task<T>> action)
    {
        var heldLocks = HeldUserLocks.Value;
        if (heldLocks != null && heldLocks.Contains(userId))
            return await action();

        using var lease = await UserLocks.AcquireAsync(userId.ToString());
        var nestedLocks = heldLocks != null ? new HashSet<Guid>(heldLocks) : new HashSet<Guid>();
        nestedLocks.Add(userId);
        HeldUserLocks.Value = nestedLocks;
        try
        {
            return await action();
        }
        finally
        {
            HeldUserLocks.Value = heldLocks;
        }
    }

    public Task<ServiceResponse<TwoFactorChallengeDto>> CreatePasswordChallengeAsync(AccountUser user) =>
        CreateChallengeAsync(user);

    public Task<ServiceResponse<TwoFactorChallengeDto>> CreateSocialChallengeAsync(AccountUser user) =>
        CreateChallengeAsync(user);

    public async Task<ServiceResponse<AccountUser>> VerifyAuthenticatorChallengeAsync(string challengeId, string code)
    {
        var serviceResponse = ServiceResponse<AccountUser>.Create("Failed to verify code. Please try again", 400);

        try
        {
            if (string.IsNullOrWhiteSpace(challengeId))
                return serviceResponse;

            SignInChallengeState? initialState;
            using (await ChallengeLocks.AcquireAsync(challengeId))
            {
                initialState = await GetChallengeAsync(challengeId);
                if (initialState == null)
                    return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);

                if (initialState.ExpiresOn <= DateTimeOffset.UtcNow)
                {
                    await RemoveChallengeAsync(challengeId, initialState);
                    return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);
                }

                if (initialState.Method != TwoFactorMethodEnum.Authenticator)
                    return serviceResponse;
            }

            var user = await LoadUserForSignInAsync(initialState.UserId);
            if (user == null)
            {
                await RemoveChallengeIfMatchesAsync(challengeId, initialState);
                return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);
            }

            return await RunWithUserLockAsync(user.Id, async () =>
            {
                using (await ChallengeLocks.AcquireAsync(challengeId))
                {
                    var currentState = await GetChallengeAsync(challengeId);
                    if (currentState == null)
                        return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);

                    if (currentState.ExpiresOn <= DateTimeOffset.UtcNow)
                    {
                        await RemoveChallengeAsync(challengeId, currentState);
                        return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);
                    }

                    if (currentState.Method != TwoFactorMethodEnum.Authenticator || currentState.UserId != initialState.UserId)
                        return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);

                    var signInBlockMessage = _authHelperService.GetSignInBlockMessage(user);
                    if (signInBlockMessage != null)
                    {
                        await RemoveChallengeAsync(challengeId, currentState);
                        return serviceResponse.Update(signInBlockMessage, 400);
                    }

                    var activeKey = await GetActiveAuthenticatorKeyAsync(user);
                    if (string.IsNullOrWhiteSpace(activeKey))
                    {
                        await RemoveChallengeAsync(challengeId, currentState);
                        return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);
                    }

                    var verificationResult = await VerifyTotpAsync(user.Id, activeKey, code);
                    if (verificationResult.StatusCode != 200)
                    {
                        if (verificationResult.Message == LockoutMessage)
                            return serviceResponse.Update(LockoutMessage, 400);

                        currentState.FailedAttempts++;
                        if (currentState.FailedAttempts >= MaxChallengeFailedAttempts)
                        {
                            await RemoveChallengeAsync(challengeId, currentState);
                            return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);
                        }

                        await StoreChallengeAsync(challengeId, currentState);
                        return serviceResponse.Update(verificationResult.Message ?? VerificationFailedMessage, 400);
                    }

                    await RemoveChallengeAsync(challengeId, currentState);
                    return serviceResponse.Update("Authenticator code has been validated successfully", 200, user);
                }
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to verify authenticator challenge.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<TwoFactorChallengeDto>> SendEmailFallbackAsync(string challengeId)
    {
        var serviceResponse = ServiceResponse<TwoFactorChallengeDto>.Create("Failed to send email code", 400);
        string? pendingFallbackToken = null;

        try
        {
            if (string.IsNullOrWhiteSpace(challengeId))
                return serviceResponse;

            SignInChallengeState state;
            using (await ChallengeLocks.AcquireAsync(challengeId))
            {
                var existingState = await GetChallengeAsync(challengeId);
                if (existingState == null || existingState.ExpiresOn <= DateTimeOffset.UtcNow)
                {
                    if (existingState != null)
                        await RemoveChallengeAsync(challengeId, existingState);
                    return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);
                }

                if (!string.IsNullOrWhiteSpace(existingState.PendingEmailFallbackToken))
                    return serviceResponse.Update("A verification code is already being sent. Please try again.", 400);

                pendingFallbackToken = GenerateOpaqueToken();
                existingState.PendingEmailFallbackToken = pendingFallbackToken;
                await StoreChallengeAsync(challengeId, existingState);
                state = existingState;
            }

            var user = await LoadUserForSignInAsync(state.UserId);
            if (user == null)
            {
                await ClearPendingEmailFallbackAsync(challengeId, pendingFallbackToken, true);
                return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);
            }

            var signInBlockMessage = _authHelperService.GetSignInBlockMessage(user);
            if (signInBlockMessage != null)
            {
                await ClearPendingEmailFallbackAsync(challengeId, pendingFallbackToken, true);
                return serviceResponse.Update(signInBlockMessage, 400);
            }

            var email = user.Email ?? user.UserName;
            if (string.IsNullOrWhiteSpace(email))
            {
                await ClearPendingEmailFallbackAsync(challengeId, pendingFallbackToken, true);
                return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);
            }

            var createVerificationCodeResult = await _authService.CreateVerificationCodeAsync(new CreateVerificationCodeDto
            {
                Email = email,
                RequestType = VerificationCodeRequestTypesEnum.TwoFA
            });

            if (createVerificationCodeResult.StatusCode != 200 || createVerificationCodeResult.Data == null)
            {
                await ClearPendingEmailFallbackAsync(challengeId, pendingFallbackToken, false);
                pendingFallbackToken = null;
                return serviceResponse.Update(
                    createVerificationCodeResult.Message ?? "Failed to send email code",
                    createVerificationCodeResult.StatusCode == 200 ? 500 : createVerificationCodeResult.StatusCode);
            }

            var newCodeId = createVerificationCodeResult.Data.VerificationCodeId;
            using (await ChallengeLocks.AcquireAsync(challengeId))
            {
                var currentState = await GetChallengeAsync(challengeId);
                if (currentState == null ||
                    currentState.ExpiresOn <= DateTimeOffset.UtcNow ||
                    currentState.PendingEmailFallbackToken != pendingFallbackToken)
                {
                    if (currentState != null && currentState.ExpiresOn <= DateTimeOffset.UtcNow)
                        await RemoveChallengeAsync(challengeId, currentState);
                    await DeleteVerificationCodeAsync(newCodeId);
                    pendingFallbackToken = null;
                    return serviceResponse.Update("This sign-in attempt has expired. Please try again.", 400);
                }

                var previousCodeId = currentState.VerificationCodeId;
                currentState.Method = TwoFactorMethodEnum.Email;
                currentState.Email = email;
                currentState.VerificationCodeId = newCodeId;
                currentState.FailedAttempts = 0;
                currentState.ExpiresOn = DateTimeOffset.UtcNow.Add(SignInChallengeTtl);
                currentState.PendingEmailFallbackToken = null;

                await StoreChallengeAsync(challengeId, currentState);
                if (previousCodeId.HasValue && previousCodeId != currentState.VerificationCodeId)
                    await _cache.RemoveAsync(ChallengeCodeCacheKey(previousCodeId.Value));
                await StoreReverseCodeAsync(newCodeId, challengeId);
                pendingFallbackToken = null;

                return serviceResponse.Update("Two-factor verification required", 200, new TwoFactorChallengeDto
                {
                    Method = currentState.Method,
                    Email = currentState.Email,
                    ChallengeId = challengeId,
                    VerificationCodeId = currentState.VerificationCodeId,
                    RequestType = VerificationCodeRequestTypesEnum.TwoFA
                });
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to send the two-factor email fallback code.");
            if (!string.IsNullOrWhiteSpace(pendingFallbackToken))
            {
                try
                {
                    await ClearPendingEmailFallbackAsync(challengeId, pendingFallbackToken, false);
                }
                catch (Exception clearEx)
                {
                    _logger.LogError(clearEx, "Failed to clear the pending two-factor email fallback.");
                }
            }
            return serviceResponse;
        }
    }

    public async Task RemoveEmailChallengeByVerificationCodeAsync(Guid verificationCodeId)
    {
        try
        {
            var challengeId = await _cache.GetStringAsync(ChallengeCodeCacheKey(verificationCodeId));
            if (string.IsNullOrWhiteSpace(challengeId))
                return;

            using (await ChallengeLocks.AcquireAsync(challengeId))
            {
                var state = await GetChallengeAsync(challengeId);
                if (state?.VerificationCodeId == verificationCodeId)
                {
                    await RemoveChallengeAsync(challengeId, state);
                    return;
                }

                await _cache.RemoveAsync(ChallengeCodeCacheKey(verificationCodeId));
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to clear the two-factor email challenge.");
        }
    }

    private async Task<ServiceResponse<TwoFactorChallengeDto>> CreateChallengeAsync(AccountUser user)
    {
        var serviceResponse = ServiceResponse<TwoFactorChallengeDto>.Create("Failed to start two-factor verification", 500);

        try
        {
            var email = user.Email ?? user.UserName;
            if (string.IsNullOrWhiteSpace(email))
                return serviceResponse.Update("Account email is missing", 400);

            var hasAuthenticator = await HasActiveAuthenticatorAsync(user);
            Guid? verificationCodeId = null;

            if (!hasAuthenticator)
            {
                var createVerificationCodeResult = await _authService.CreateVerificationCodeAsync(new CreateVerificationCodeDto
                {
                    Email = email,
                    RequestType = VerificationCodeRequestTypesEnum.TwoFA
                });

                if (createVerificationCodeResult.StatusCode != 200 || createVerificationCodeResult.Data == null)
                {
                    return serviceResponse.Update(
                        createVerificationCodeResult.Message ?? "Failed to send verification code",
                        createVerificationCodeResult.StatusCode == 200 ? 500 : createVerificationCodeResult.StatusCode);
                }

                verificationCodeId = createVerificationCodeResult.Data.VerificationCodeId;
            }

            var method = hasAuthenticator ? TwoFactorMethodEnum.Authenticator : TwoFactorMethodEnum.Email;
            var challengeId = GenerateOpaqueToken();
            var state = new SignInChallengeState
            {
                UserId = user.Id,
                Email = email,
                Method = method,
                VerificationCodeId = verificationCodeId,
                ExpiresOn = DateTimeOffset.UtcNow.Add(SignInChallengeTtl)
            };

            await StoreChallengeAsync(challengeId, state);
            if (verificationCodeId.HasValue)
                await StoreReverseCodeAsync(verificationCodeId.Value, challengeId);

            return serviceResponse.Update("Two-factor verification required", 200, new TwoFactorChallengeDto
            {
                Method = method,
                Email = email,
                ChallengeId = challengeId,
                VerificationCodeId = verificationCodeId,
                RequestType = VerificationCodeRequestTypesEnum.TwoFA
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to create two-factor challenge.");
            return serviceResponse;
        }
    }

    private async Task<VerificationCode?> GetTurnOffEmailCodeAsync(AccountUser user, Guid? verificationCodeId)
    {
        if (!verificationCodeId.HasValue)
            return null;

        var email = user.Email ?? user.UserName;
        return await _unitOfWork.VerificationCodeRepo
            .GetByConditionAsync(w =>
                w.Id == verificationCodeId.Value &&
                w.RequestType == VerificationCodeRequestTypesEnum.TwoFA &&
                (w.Email == email || w.Email == user.UserName))
            .SingleOrDefaultAsync();
    }

    private async Task RemoveChallengeIfMatchesAsync(string challengeId, SignInChallengeState expected)
    {
        using (await ChallengeLocks.AcquireAsync(challengeId))
        {
            var current = await GetChallengeAsync(challengeId);
            if (current != null &&
                current.UserId == expected.UserId &&
                current.Method == expected.Method &&
                current.VerificationCodeId == expected.VerificationCodeId)
            {
                await RemoveChallengeAsync(challengeId, current);
            }
        }
    }

    private async Task ClearPendingEmailFallbackAsync(string challengeId, string fallbackToken, bool removeChallenge)
    {
        using (await ChallengeLocks.AcquireAsync(challengeId))
        {
            var state = await GetChallengeAsync(challengeId);
            if (state == null || state.PendingEmailFallbackToken != fallbackToken)
                return;

            if (removeChallenge)
            {
                await RemoveChallengeAsync(challengeId, state);
                return;
            }

            state.PendingEmailFallbackToken = null;
            await StoreChallengeAsync(challengeId, state);
        }
    }

    private async Task<bool> DeleteVerificationCodeAsync(Guid verificationCodeId)
    {
        var verificationCode = await _unitOfWork.VerificationCodeRepo
            .GetByConditionAsync(w => w.Id == verificationCodeId)
            .SingleOrDefaultAsync();
        if (verificationCode == null)
            return true;

        _unitOfWork.VerificationCodeRepo.Delete(verificationCode);
        return await _unitOfWork.SaveAsync();
    }

    private async Task<ServiceResponse<bool>> VerifyTotpAsync(Guid userId, string secretKey, string? code)
    {
        var lockoutMessage = await GetLockoutMessageAsync(userId);
        if (lockoutMessage != null)
            return ServiceResponse<bool>.Create(lockoutMessage, 400);

        var matchedStep = TotpHelpers.VerifyCodeAndGetStep(secretKey, code, DateTimeOffset.UtcNow);
        if (!matchedStep.HasValue)
        {
            await RecordFailedAttemptAsync(userId);
            return ServiceResponse<bool>.Create(VerificationFailedMessage, 400);
        }

        var replayKey = ReplayCacheKey(userId, secretKey);
        var storedLastStep = await _cache.GetStringAsync(replayKey);
        if (long.TryParse(storedLastStep, NumberStyles.Integer, CultureInfo.InvariantCulture, out var lastStep) &&
            matchedStep.Value <= lastStep)
        {
            await RecordFailedAttemptAsync(userId);
            return ServiceResponse<bool>.Create(VerificationFailedMessage, 400);
        }

        await _cache.SetStringAsync(
            replayKey,
            matchedStep.Value.ToString(CultureInfo.InvariantCulture),
            new DistributedCacheEntryOptions { AbsoluteExpirationRelativeToNow = ReplayStateTtl });
        await ClearFailedAttemptsAsync(userId);
        return ServiceResponse<bool>.Create("Code verified", 200, true);
    }

    private async Task<ServiceResponse<bool>> ValidateEmailCodeAttemptAsync(Guid userId, VerificationCode? verificationCode, string? code, string invalidMessage)
    {
        var lockoutMessage = await GetLockoutMessageAsync(userId);
        if (lockoutMessage != null)
            return ServiceResponse<bool>.Create(lockoutMessage, 400);

        if (verificationCode == null || verificationCode.ExpiresOn <= DateTimeOffset.UtcNow)
            return ServiceResponse<bool>.Create(invalidMessage, 400);

        if (!string.Equals(verificationCode.SecretCode, code, StringComparison.Ordinal))
        {
            var failedAttempts = await IncrementCodeFailedAttemptsAsync(verificationCode.Id);
            if (failedAttempts >= MaxEmailCodeFailedAttempts)
            {
                _unitOfWork.VerificationCodeRepo.Delete(verificationCode);
                await _unitOfWork.SaveAsync();
                await _cache.RemoveAsync(CodeAttemptsCacheKey(verificationCode.Id));
            }

            await RecordFailedAttemptAsync(userId);
            return ServiceResponse<bool>.Create(invalidMessage, 400);
        }

        await ClearFailedAttemptsAsync(userId);
        await _cache.RemoveAsync(CodeAttemptsCacheKey(verificationCode.Id));
        return ServiceResponse<bool>.Create("Code verified", 200, true);
    }

    private async Task<int> IncrementCodeFailedAttemptsAsync(Guid verificationCodeId)
    {
        var key = CodeAttemptsCacheKey(verificationCodeId);
        var stored = await _cache.GetStringAsync(key);
        int.TryParse(stored, NumberStyles.None, CultureInfo.InvariantCulture, out var attempts);
        attempts++;
        await _cache.SetStringAsync(
            key,
            attempts.ToString(CultureInfo.InvariantCulture),
            new DistributedCacheEntryOptions { AbsoluteExpirationRelativeToNow = EmailCodeAttemptsTtl });
        return attempts;
    }

    private async Task<string?> GetLockoutMessageAsync(Guid userId)
    {
        var state = await GetFailureStateAsync(userId);
        if (state?.LockedUntil > DateTimeOffset.UtcNow)
            return LockoutMessage;

        if (state?.LockedUntil != null)
            await _cache.RemoveAsync(FailureCacheKey(userId));

        return null;
    }

    private async Task RecordFailedAttemptAsync(Guid userId)
    {
        var now = DateTimeOffset.UtcNow;
        var state = await GetFailureStateAsync(userId);
        if (state?.LockedUntil != null && state.LockedUntil <= now)
            state = null;

        state ??= new SecondFactorFailureState();
        state.FailedAttempts++;
        if (state.FailedAttempts >= MaxAccountFailedAttempts)
            state.LockedUntil = now.Add(AccountLockoutDuration);

        await _cache.SetStringAsync(
            FailureCacheKey(userId),
            JsonSerializer.Serialize(state),
            new DistributedCacheEntryOptions { AbsoluteExpirationRelativeToNow = AccountLockoutDuration });
    }

    private async Task<SecondFactorFailureState?> GetFailureStateAsync(Guid userId)
    {
        var stored = await _cache.GetStringAsync(FailureCacheKey(userId));
        if (stored == null)
            return null;

        try
        {
            return JsonSerializer.Deserialize<SecondFactorFailureState>(stored);
        }
        catch (JsonException)
        {
            return null;
        }
    }

    private Task ClearFailedAttemptsAsync(Guid userId) =>
        _cache.RemoveAsync(FailureCacheKey(userId));

    private Task StorePendingSetupAsync(Guid userId, string secretKey) =>
        _cache.SetStringAsync(PendingSetupCacheKey(userId), secretKey, new DistributedCacheEntryOptions
        {
            AbsoluteExpirationRelativeToNow = PendingSetupTtl
        });

    private async Task<string?> GetActiveAuthenticatorKeyAsync(AccountUser user)
    {
        var key = await _userManager.GetAuthenticationTokenAsync(user, TwoFactorLoginProvider, AuthenticatorKeyTokenName);
        return string.IsNullOrWhiteSpace(key) ? null : key;
    }

    private AuthenticatorSetupDto BuildSetupDto(AccountUser user, string secretKey)
    {
        var accountLabel = user.Email ?? user.UserName ?? string.Empty;

        return new AuthenticatorSetupDto
        {
            SecretKey = secretKey,
            OtpauthUri = TotpHelpers.BuildOtpauthUri(Issuer, accountLabel, secretKey),
            AccountLabel = accountLabel
        };
    }

    private async Task<AccountUser?> LoadUserForSignInAsync(Guid userId)
    {
        return await _accountsDbContext.Users
            .Where(w => w.Id == userId)
            .AsSplitQuery()
            .Include(i => i.Tenant)
            .Include(i => i.UserRoles)
                .ThenInclude(i1 => i1.Role)
                    .ThenInclude(i2 => i2.RolePermissions)
                        .ThenInclude(i3 => i3.Permission)
            .AsNoTracking()
            .SingleOrDefaultAsync();
    }

    private async Task<SignInChallengeState?> GetChallengeAsync(string challengeId)
    {
        var stored = await _cache.GetStringAsync(ChallengeCacheKey(challengeId));
        if (stored == null)
            return null;

        try
        {
            return JsonSerializer.Deserialize<SignInChallengeState>(stored);
        }
        catch (JsonException)
        {
            return null;
        }
    }

    private async Task StoreChallengeAsync(string challengeId, SignInChallengeState state)
    {
        var remaining = state.ExpiresOn - DateTimeOffset.UtcNow;
        if (remaining <= TimeSpan.Zero)
        {
            await RemoveChallengeAsync(challengeId, state);
            return;
        }

        await _cache.SetStringAsync(
            ChallengeCacheKey(challengeId),
            JsonSerializer.Serialize(state),
            new DistributedCacheEntryOptions { AbsoluteExpirationRelativeToNow = remaining });
    }

    private async Task StoreReverseCodeAsync(Guid verificationCodeId, string challengeId)
    {
        await _cache.SetStringAsync(
            ChallengeCodeCacheKey(verificationCodeId),
            challengeId,
            new DistributedCacheEntryOptions { AbsoluteExpirationRelativeToNow = SignInChallengeTtl });
    }

    private async Task RemoveChallengeAsync(string challengeId, SignInChallengeState state)
    {
        await _cache.RemoveAsync(ChallengeCacheKey(challengeId));
        if (state.VerificationCodeId.HasValue)
            await _cache.RemoveAsync(ChallengeCodeCacheKey(state.VerificationCodeId.Value));
    }

    private static string PendingSetupCacheKey(Guid userId) => $"{PendingSetupCachePrefix}{userId}";
    private static string ChallengeCacheKey(string challengeId) => $"{ChallengeCachePrefix}{challengeId}";
    private static string ChallengeCodeCacheKey(Guid verificationCodeId) => $"{ChallengeCodeCachePrefix}{verificationCodeId}";
    private static string ReplayCacheKey(Guid userId, string secretKey)
    {
        var secretHash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(secretKey)));
        return $"{ReplayCachePrefix}{userId}:{secretHash}";
    }
    private static string FailureCacheKey(Guid userId) => $"{FailureCachePrefix}{userId}";
    private static string CodeAttemptsCacheKey(Guid verificationCodeId) => $"{CodeAttemptsCachePrefix}{verificationCodeId}";
    private static string GenerateOpaqueToken() => Convert.ToHexString(RandomNumberGenerator.GetBytes(32));

    private sealed class SecondFactorFailureState
    {
        public int FailedAttempts { get; set; }
        public DateTimeOffset? LockedUntil { get; set; }
    }

    private sealed class SignInChallengeState
    {
        public Guid UserId { get; set; }
        public string Email { get; set; } = string.Empty;
        public TwoFactorMethodEnum Method { get; set; }
        public Guid? VerificationCodeId { get; set; }
        public string? PendingEmailFallbackToken { get; set; }
        public int FailedAttempts { get; set; }
        public DateTimeOffset ExpiresOn { get; set; }
    }

    private sealed class KeyedAsyncLock
    {
        private sealed class LockEntry
        {
            public SemaphoreSlim Semaphore { get; } = new(1, 1);
            public int References { get; set; }
            public bool Retired { get; set; }
        }

        private sealed class Lease(KeyedAsyncLock owner, string key, LockEntry entry) : IDisposable
        {
            private int _disposed;

            public void Dispose()
            {
                if (Interlocked.Exchange(ref _disposed, 1) == 0)
                    owner.Release(key, entry);
            }
        }

        private readonly ConcurrentDictionary<string, LockEntry> _entries = new();

        public async Task<IDisposable> AcquireAsync(string key)
        {
            LockEntry entry;
            while (true)
            {
                entry = _entries.GetOrAdd(key, _ => new LockEntry());
                lock (entry)
                {
                    if (!entry.Retired)
                    {
                        entry.References++;
                        break;
                    }
                }
            }

            await entry.Semaphore.WaitAsync();
            return new Lease(this, key, entry);
        }

        private void Release(string key, LockEntry entry)
        {
            lock (entry)
            {
                entry.References--;
                if (entry.References == 0)
                {
                    entry.Retired = true;
                    _entries.TryRemove(key, out _);
                }
            }

            entry.Semaphore.Release();
        }
    }
}
