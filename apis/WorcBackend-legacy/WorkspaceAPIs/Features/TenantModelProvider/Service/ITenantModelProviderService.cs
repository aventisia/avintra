namespace WorkspaceAPIs.Services;

/// <summary>
/// Defines the contract for managing tenant-scoped model provider configurations.
/// </summary>
public interface ITenantModelProviderService
{
    /// <summary>
    /// Retrieves all model provider configurations for the current tenant.
    /// </summary>
    Task<ServiceResponse<IEnumerable<TenantModelProviderDto>>> GetAllModelProvidersAsync();

    /// <summary>
    /// Retrieves a model provider configuration by its identifier.
    /// </summary>
    Task<ServiceResponse<TenantModelProviderDto>> GetModelProviderByIdAsync(Guid modelProviderId);

    /// <summary>
    /// Retrieves the enabled models across the current tenant's providers, optionally filtered by provider and capability.
    /// </summary>
    Task<ServiceResponse<IEnumerable<TenantEnabledModelDto>>> GetEnabledModelsAsync(LLMProviderTypesEnum? providerType, ModelCapabilityEnum? capability);

    /// <summary>
    /// Retrieves the text models Home chat may offer to every workspace member,
    /// including the platform's own default model when the platform can run it.
    /// </summary>
    Task<ServiceResponse<IEnumerable<HomeChatModelDto>>> GetHomeChatModelsAsync();

    /// <summary>
    /// Creates or updates a model provider configuration for the current tenant.
    /// </summary>
    Task<ServiceResponse<TenantModelProviderDto>> UpsertModelProviderAsync(TenantModelProviderDto modelProviderDto);

    /// <summary>
    /// Deletes a model provider configuration by its identifier.
    /// </summary>
    Task<ServiceResponse<bool>> DeleteModelProviderAsync(Guid modelProviderId);
}
