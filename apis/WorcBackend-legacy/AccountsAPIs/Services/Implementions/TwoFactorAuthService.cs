using Microsoft.Extensions.Caching.Distributed;

namespace AccountsAPIs.Services;

public partial class TwoFactorAuthService : ITwoFactorAuthService
{
    // IMPORTANT NOTE: pending setups, sign-in challenges, replay state and failure counts live in IDistributedCache (in-process memory), so the supported topology is one AccountsAPIs replica or sticky sessions, like the social challenges.
    private const string TwoFactorLoginProvider = "AccountsAPIs";
    private const string AuthenticatorKeyTokenName = "AuthenticatorKey";
    private const string EncryptedKeyPrefix = "enc1:";
    private const string PendingSetupCachePrefix = "2fa-pending:";
    private const string VerificationFailedMessage = "Failed to verify code. Please try again";
    private const string AuthenticatorIssuer = "Avintra";
    private static readonly TimeSpan PendingSetupTtl = TimeSpan.FromMinutes(10);
    private static readonly KeyedAsyncLock UserLocks = new();
    private static readonly AsyncLocal<HashSet<Guid>?> HeldUserLocks = new();

    private readonly UserManager<AccountUser> _userManager;
    private readonly IDistributedCache _cache;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IAuthService _authService;
    private readonly IAuthHelperService _authHelperService;
    private readonly IStringEncryptionService _stringEncryptionService;
    private readonly AccountsDbContext _accountsDbContext;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ILogger<TwoFactorAuthService> _logger;

    public TwoFactorAuthService(
        UserManager<AccountUser> userManager,
        IDistributedCache cache,
        IUnitOfWork unitOfWork,
        IAuthService authService,
        IAuthHelperService authHelperService,
        IStringEncryptionService stringEncryptionService,
        AccountsDbContext accountsDbContext,
        EnvironmentConfig environmentConfig,
        ILogger<TwoFactorAuthService> logger)
    {
        _userManager = userManager;
        _cache = cache;
        _unitOfWork = unitOfWork;
        _authService = authService;
        _authHelperService = authHelperService;
        _stringEncryptionService = stringEncryptionService;
        _accountsDbContext = accountsDbContext;
        _environmentConfig = environmentConfig;
        _logger = logger;
    }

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
                var setTokenResult = await SetActiveAuthenticatorKeyAsync(user, pendingKey);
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
                        await SetActiveAuthenticatorKeyAsync(user, previousKey);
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
                        await SetActiveAuthenticatorKeyAsync(user, activeKey);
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

    private Task StorePendingSetupAsync(Guid userId, string secretKey) =>
        _cache.SetStringAsync(PendingSetupCacheKey(userId), secretKey, new DistributedCacheEntryOptions
        {
            AbsoluteExpirationRelativeToNow = PendingSetupTtl
        });

    private async Task<string?> GetActiveAuthenticatorKeyAsync(AccountUser user)
    {
        var storedKey = await _userManager.GetAuthenticationTokenAsync(user, TwoFactorLoginProvider, AuthenticatorKeyTokenName);
        if (string.IsNullOrWhiteSpace(storedKey))
            return null;

        return storedKey.StartsWith(EncryptedKeyPrefix, StringComparison.Ordinal)
            ? _stringEncryptionService.DecryptString(storedKey[EncryptedKeyPrefix.Length..])
            : storedKey;
    }

    private Task<IdentityResult> SetActiveAuthenticatorKeyAsync(AccountUser user, string secretKey) =>
        _userManager.SetAuthenticationTokenAsync(
            user, TwoFactorLoginProvider, AuthenticatorKeyTokenName,
            EncryptedKeyPrefix + _stringEncryptionService.EncryptString(secretKey));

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

    private static string PendingSetupCacheKey(Guid userId) => $"{PendingSetupCachePrefix}{userId}";
}
