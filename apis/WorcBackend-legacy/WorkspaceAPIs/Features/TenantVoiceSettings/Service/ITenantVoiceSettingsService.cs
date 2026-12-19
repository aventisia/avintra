namespace WorkspaceAPIs.Services;

/// <summary>
/// Defines the contract for reading the effective tenant voice settings and saving them.
/// </summary>
public interface ITenantVoiceSettingsService
{
    /// <summary>
    /// Retrieves the effective Home chat voice settings for the current workspace member.
    /// </summary>
    Task<ServiceResponse<TenantVoiceSettingsDto>> GetVoiceSettingsAsync();

    /// <summary>
    /// Validates and saves the workspace's Home chat voice settings.
    /// </summary>
    Task<ServiceResponse<TenantVoiceSettingsDto>> SaveVoiceSettingsAsync(TenantVoiceSettingsUpdateDto updateDto);
}
