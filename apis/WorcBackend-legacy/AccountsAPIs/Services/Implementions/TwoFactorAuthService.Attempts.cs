using System.Globalization;
using Microsoft.Extensions.Caching.Distributed;

namespace AccountsAPIs.Services;

public partial class TwoFactorAuthService
{
    private const string ReplayCachePrefix = "2fa-replay:";
    private const string FailureCachePrefix = "2fa-failures:";
    private const string CodeAttemptsCachePrefix = "2fa-code-attempts:";
    private const string LockoutMessage = "Too many failed attempts. Please try again later.";
    private const int MaxAccountFailedAttempts = 5;
    private const int MaxEmailCodeFailedAttempts = 5;
    private static readonly TimeSpan ReplayStateTtl = TimeSpan.FromMinutes(2);

    private TimeSpan AccountLockoutDuration => TimeSpan.FromMinutes(Math.Max(_environmentConfig.DefaultLockoutTimeSpanInMinutes, 1));

    private TimeSpan EmailCodeAttemptsTtl => TimeSpan.FromMinutes(Math.Max(_environmentConfig.OtpValidityInMinutes, 1));

    public Task<ServiceResponse<bool>> VerifyEmailCodeAttemptAsync(Guid userId, VerificationCode? verificationCode, string code, string invalidMessage) =>
        RunWithUserLockAsync(userId, () => ValidateEmailCodeAttemptAsync(userId, verificationCode, code, invalidMessage));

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

    private static string ReplayCacheKey(Guid userId, string secretKey)
    {
        var secretHash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(secretKey)));
        return $"{ReplayCachePrefix}{userId}:{secretHash}";
    }
    private static string FailureCacheKey(Guid userId) => $"{FailureCachePrefix}{userId}";
    private static string CodeAttemptsCacheKey(Guid verificationCodeId) => $"{CodeAttemptsCachePrefix}{verificationCodeId}";

    private sealed class SecondFactorFailureState
    {
        public int FailedAttempts { get; set; }
        public DateTimeOffset? LockedUntil { get; set; }
    }
}
