using Microsoft.Extensions.Caching.Distributed;

namespace AccountsAPIs.Services;

public partial class TwoFactorAuthService
{
    private const string ChallengeCachePrefix = "2fa-challenge:";
    private const string ChallengeCodeCachePrefix = "2fa-challenge-code:";
    private const int MaxChallengeFailedAttempts = 5;
    private static readonly KeyedAsyncLock ChallengeLocks = new();

    private TimeSpan SignInChallengeTtl => TimeSpan.FromMinutes(Math.Max(_environmentConfig.OtpValidityInMinutes, 1));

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

    private static string ChallengeCacheKey(string challengeId) => $"{ChallengeCachePrefix}{challengeId}";
    private static string ChallengeCodeCacheKey(Guid verificationCodeId) => $"{ChallengeCodeCachePrefix}{verificationCodeId}";
    private static string GenerateOpaqueToken() => Convert.ToHexString(RandomNumberGenerator.GetBytes(32));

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
}
