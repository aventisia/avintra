using WorkspaceAPIs.Features.TenantModelProvider.Helpers;

namespace WorkspaceAPIs.Services;

/// <summary>
/// Resolves the workspace's Home chat voice settings for every member and saves them for
/// tenant admins. A saved choice is only in effect while its provider is enabled, the model
/// is still enabled with the right capability, and its credential is active; otherwise the
/// member receives the default behavior plus a warning for the admin page.
/// </summary>
public class TenantVoiceSettingsService : ITenantVoiceSettingsService
{
    private const string PlatformDictationProvider = "elevenlabs";
    private const string PlatformDictationModelId = "scribe_v2";
    private const int MaxVoiceIdLength = 255;

    private readonly ILogger<TenantVoiceSettingsService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly Guid _userId;
    private readonly Guid _tenantId;

    public TenantVoiceSettingsService(
        ILogger<TenantVoiceSettingsService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService)
    {
        _logger = logger;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;

        _userId = Guid.TryParse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid"), out var userId)
            ? userId
            : Guid.Empty;
        _tenantId = Guid.TryParse(httpContextAccessor.HttpContext?.User?.FindFirstValue("tntid"), out var tenantId)
            ? tenantId
            : _currentTenantService.CurrentTenantId;
    }

    private sealed record VoiceProviderCatalog(
        List<TenantModelProvider> Providers,
        Dictionary<Guid, (string Name, bool IsTenantScope)> CredentialNames);

    private sealed record EffectiveDictation(
        LLMProviderTypesEnum ProviderType,
        string Provider,
        string ModelId,
        string? CredentialName,
        bool UsesPlatformCredits);

    /// <summary>
    /// Retrieves the effective Home chat voice settings for the current workspace member.
    /// </summary>
    public async Task<ServiceResponse<TenantVoiceSettingsDto>> GetVoiceSettingsAsync()
    {
        var serviceResponse = ServiceResponse<TenantVoiceSettingsDto>.Create(
            "Failed to retrieve voice settings",
            500);

        try
        {
            var catalog = await LoadProviderCatalogAsync();
            var saved = await GetSavedSettingsAsync();
            return serviceResponse.Update("Voice settings retrieved successfully.", 200, BuildSettingsDto(saved, catalog));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while retrieving voice settings for tenant {TenantId}.", _tenantId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Validates and saves the workspace's Home chat voice settings.
    /// </summary>
    public async Task<ServiceResponse<TenantVoiceSettingsDto>> SaveVoiceSettingsAsync(TenantVoiceSettingsUpdateDto updateDto)
    {
        var serviceResponse = ServiceResponse<TenantVoiceSettingsDto>.Create(
            "Failed to save voice settings. Please try again.",
            500);

        try
        {
            if (updateDto?.Dictation is null || updateDto.ReadAloud is null)
                return serviceResponse.Update("Both Dictation and Read aloud settings are required.", 400);

            var catalog = await LoadProviderCatalogAsync();
            var existingBeforeSave = await GetSavedSettingsAsync();

            var dictationUsesPlatformCredits = updateDto.Dictation.UsesPlatformCredits;
            LLMProviderTypesEnum? dictationProviderType;
            string? dictationModelId;
            Guid? dictationCredentialId;
            if (dictationUsesPlatformCredits)
            {
                dictationProviderType = LLMProviderTypesEnum.ElevenLabs;
                dictationModelId = PlatformDictationModelId;
                dictationCredentialId = null;
            }
            else
            {
                if (!updateDto.Dictation.ProviderType.HasValue || string.IsNullOrWhiteSpace(updateDto.Dictation.ModelId))
                    return serviceResponse.Update("Choose a Dictation model or the platform model.", 400);

                if (existingBeforeSave is { DictationUsesPlatformCredits: false }
                    && MatchesSavedChoice(
                        existingBeforeSave.DictationProviderType,
                        existingBeforeSave.DictationModelId,
                        updateDto.Dictation.ProviderType,
                        updateDto.Dictation.ModelId))
                {
                    // IMPORTANT NOTE: an untouched stale choice must survive edits to the other section
                    // even while its provider or model is temporarily unusable on Models.
                    var savedProviderType = existingBeforeSave.DictationProviderType!.Value;
                    var savedProvider = FindProvider(catalog, savedProviderType);
                    dictationProviderType = savedProviderType;
                    dictationModelId = NormalizeOptionalValue(existingBeforeSave.DictationModelId);
                    dictationCredentialId = savedProvider?.CredentialId ?? existingBeforeSave.DictationCredentialId;
                }
                else
                {
                    var provider = FindProvider(catalog, updateDto.Dictation.ProviderType.Value);
                    if (provider is null)
                        return serviceResponse.Update("The chosen Dictation provider is disabled or not set up on Models.", 400);

                    var normalizedModelId = FindEnabledModelId(
                        provider,
                        provider.ProviderType,
                        updateDto.Dictation.ModelId,
                        ModelCapabilityEnum.Stt);
                    if (normalizedModelId is null)
                        return serviceResponse.Update("The chosen Dictation model is not enabled for speech-to-text on Models.", 400);

                    if (string.IsNullOrWhiteSpace(GetCredentialName(catalog, provider.CredentialId)))
                        return serviceResponse.Update("The chosen Dictation model's provider has no active credential.", 400);

                    dictationProviderType = provider.ProviderType;
                    dictationModelId = normalizedModelId;
                    dictationCredentialId = provider.CredentialId;
                }
            }

            LLMProviderTypesEnum? readAloudProviderType = null;
            string? readAloudModelId = null;
            Guid? readAloudCredentialId = null;
            string? readAloudVoiceId = null;
            var hasReadAloudModel = updateDto.ReadAloud.ProviderType.HasValue
                || !string.IsNullOrWhiteSpace(updateDto.ReadAloud.ModelId);
            if (hasReadAloudModel)
            {
                if (!updateDto.ReadAloud.ProviderType.HasValue || string.IsNullOrWhiteSpace(updateDto.ReadAloud.ModelId))
                    return serviceResponse.Update("Choose a Read aloud model or the browser voice.", 400);

                readAloudVoiceId = NormalizeOptionalValue(updateDto.ReadAloud.VoiceId);
                if (readAloudVoiceId is { Length: > MaxVoiceIdLength } || readAloudVoiceId?.Any(char.IsControl) == true)
                    return serviceResponse.Update("The chosen Read aloud voice identifier is invalid.", 400);

                if (MatchesSavedChoice(
                        existingBeforeSave?.ReadAloudProviderType,
                        existingBeforeSave?.ReadAloudModelId,
                        updateDto.ReadAloud.ProviderType,
                        updateDto.ReadAloud.ModelId))
                {
                    var savedProviderType = existingBeforeSave!.ReadAloudProviderType!.Value;
                    var savedProvider = FindProvider(catalog, savedProviderType);
                    readAloudProviderType = savedProviderType;
                    readAloudModelId = NormalizeOptionalValue(existingBeforeSave.ReadAloudModelId);
                    readAloudCredentialId = savedProvider?.CredentialId ?? existingBeforeSave.ReadAloudCredentialId;
                }
                else
                {
                    var provider = FindProvider(catalog, updateDto.ReadAloud.ProviderType.Value);
                    if (provider is null)
                        return serviceResponse.Update("The chosen Read aloud provider is disabled or not set up on Models.", 400);

                    var normalizedModelId = FindEnabledModelId(
                        provider,
                        provider.ProviderType,
                        updateDto.ReadAloud.ModelId,
                        ModelCapabilityEnum.Tts);
                    if (normalizedModelId is null)
                        return serviceResponse.Update("The chosen Read aloud model is not enabled for text-to-speech on Models.", 400);

                    if (string.IsNullOrWhiteSpace(GetCredentialName(catalog, provider.CredentialId)))
                        return serviceResponse.Update("The chosen Read aloud model's provider has no active credential.", 400);

                    readAloudProviderType = provider.ProviderType;
                    readAloudModelId = normalizedModelId;
                    readAloudCredentialId = provider.CredentialId;
                }
            }

            TenantVoiceSettings? settings = null;
            var saved = false;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                // IMPORTANT NOTE: serialize first saves for the same tenant; the loser must re-read the
                // winner's committed row after the transaction-scoped advisory lock is released, or the
                // unique TenantId index would reject the insert.
                await _unitOfWork.AcquireAdvisoryLockAsync($"tenant-voice-settings:{_tenantId}");

                var existing = await GetSavedSettingsAsync();
                settings = existing ?? new TenantVoiceSettings();
                if (existing is null)
                {
                    settings.TenantId = _tenantId;
                    settings.CreatedByUserId = _userId;
                    settings.LastModifiedByUserId = _userId;
                }
                else
                {
                    settings.LastModifiedByUserId = _userId;
                    settings.LastModifiedOn = DateTimeOffset.UtcNow;
                }

                settings.DictationEnabled = updateDto.Dictation.Enabled;
                settings.DictationProviderType = dictationProviderType;
                settings.DictationModelId = dictationModelId;
                settings.DictationCredentialId = dictationCredentialId;
                settings.DictationUsesPlatformCredits = dictationUsesPlatformCredits;
                settings.ReadAloudEnabled = updateDto.ReadAloud.Enabled;
                settings.ReadAloudProviderType = readAloudProviderType;
                settings.ReadAloudModelId = readAloudModelId;
                settings.ReadAloudCredentialId = readAloudCredentialId;
                settings.ReadAloudVoiceId = readAloudVoiceId;

                if (existing is null)
                {
                    await _unitOfWork.TenantVoiceSettingsRepo.InsertAsync(settings);
                }
                else
                {
                    _unitOfWork.TenantVoiceSettingsRepo.Update(settings);
                }

                saved = await _unitOfWork.SaveAsync();
            });

            if (!saved || settings is null)
            {
                _logger.LogError("Failed to save voice settings for tenant {TenantId}.", _tenantId);
                return serviceResponse;
            }

            serviceResponse.Update("Voice settings saved successfully.", 200, BuildSettingsDto(settings, catalog));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while saving voice settings for tenant {TenantId}.", _tenantId);
        }

        return serviceResponse;
    }

    private Task<TenantVoiceSettings?> GetSavedSettingsAsync() =>
        _unitOfWork.TenantVoiceSettingsRepo
            .GetByConditionAsync(w => w.TenantId == _tenantId)
            .FirstOrDefaultAsync();

    private async Task<VoiceProviderCatalog> LoadProviderCatalogAsync()
    {
        var providers = await _unitOfWork.TenantModelProviderRepo
            .GetByConditionAsync(w => w.TenantId == _tenantId && !w.IsDisabled)
            .AsNoTracking()
            .OrderBy(o => o.ProviderType)
            .ToListAsync();

        var credentialIds = providers
            .Where(p => p.CredentialId.HasValue)
            .Select(p => p.CredentialId!.Value)
            .Distinct()
            .ToList();

        var credentialNames = await _unitOfWork.VaultCredentialRepo
            .GetProviderCredentialNamesAsync(
                credentialIds,
                _tenantId,
                _currentTenantService.CurrentEnvType,
                includeDisabled: false);

        return new VoiceProviderCatalog(providers, credentialNames);
    }

    private static TenantVoiceSettingsDto BuildSettingsDto(TenantVoiceSettings? saved, VoiceProviderCatalog catalog) => new()
    {
        Dictation = BuildDictationSettings(saved, catalog),
        ReadAloud = BuildReadAloudSettings(saved, catalog),
    };

    private static TenantDictationSettingsDto BuildDictationSettings(TenantVoiceSettings? saved, VoiceProviderCatalog catalog)
    {
        var enabled = saved?.DictationEnabled ?? true;

        if (saved?.DictationUsesPlatformCredits == true)
            return ToDictationDto(enabled, PlatformDictation, savedChoiceInEffect: true, warning: null, saved: saved);

        if (saved is null || string.IsNullOrWhiteSpace(saved.DictationModelId))
            return ToDictationDto(enabled, ResolveDefaultDictation(catalog), savedChoiceInEffect: null, warning: null, saved: saved);

        var savedModelId = saved.DictationModelId.Trim();
        if (!saved.DictationProviderType.HasValue)
        {
            var warning = $"Saved Dictation model \"{savedModelId}\" is not in effect because its provider is missing. Home is using the default.";
            return ToDictationDto(enabled, ResolveDefaultDictation(catalog), savedChoiceInEffect: false, warning: warning, saved: saved);
        }

        var provider = FindProvider(catalog, saved.DictationProviderType.Value);
        if (provider is null)
        {
            var warning = $"Saved Dictation model \"{savedModelId}\" is not in effect because its provider is disabled or removed on Models. Home is using the default.";
            return ToDictationDto(enabled, ResolveDefaultDictation(catalog), savedChoiceInEffect: false, warning: warning, saved: saved);
        }

        var normalizedModelId = FindEnabledModelId(
            provider,
            saved.DictationProviderType.Value,
            savedModelId,
            ModelCapabilityEnum.Stt);
        if (normalizedModelId is null)
        {
            var warning = $"Saved Dictation model \"{savedModelId}\" is not in effect because it is no longer enabled for speech-to-text on Models. Home is using the default.";
            return ToDictationDto(enabled, ResolveDefaultDictation(catalog), savedChoiceInEffect: false, warning: warning, saved: saved);
        }

        var credentialName = GetCredentialName(catalog, provider.CredentialId);
        if (string.IsNullOrWhiteSpace(credentialName))
        {
            var warning = $"Saved Dictation model \"{savedModelId}\" is not in effect because its credential is disabled or missing. Home is using the default.";
            return ToDictationDto(enabled, ResolveDefaultDictation(catalog), savedChoiceInEffect: false, warning: warning, saved: saved);
        }

        return ToDictationDto(
            enabled,
            new EffectiveDictation(
                saved.DictationProviderType.Value,
                ToPipelineProvider(saved.DictationProviderType.Value),
                normalizedModelId,
                credentialName,
                UsesPlatformCredits: false),
            savedChoiceInEffect: true,
            warning: null,
            saved: saved);
    }

    private static TenantReadAloudSettingsDto BuildReadAloudSettings(TenantVoiceSettings? saved, VoiceProviderCatalog catalog)
    {
        var enabled = saved?.ReadAloudEnabled ?? true;
        var savedProviderType = saved?.ReadAloudProviderType;
        var savedModelId = saved is null ? null : NormalizeOptionalValue(saved.ReadAloudModelId);
        var savedVoiceId = saved?.ReadAloudVoiceId;

        TenantReadAloudSettingsDto Dto(
            bool? savedChoiceInEffect,
            string? warning,
            LLMProviderTypesEnum? providerType = null,
            string? provider = null,
            string? modelId = null,
            string? credentialName = null,
            string? voiceId = null) => new()
        {
            Enabled = enabled,
            ProviderType = providerType,
            Provider = provider,
            ModelId = modelId,
            CredentialName = credentialName,
            VoiceId = voiceId,
            SavedProviderType = savedProviderType,
            SavedModelId = savedModelId,
            SavedVoiceId = savedVoiceId,
            SavedChoiceInEffect = savedChoiceInEffect,
            Warning = warning,
        };

        if (saved is null || string.IsNullOrWhiteSpace(saved.ReadAloudModelId))
            return Dto(savedChoiceInEffect: null, warning: null);

        var trimmedSavedModelId = saved.ReadAloudModelId.Trim();
        if (!saved.ReadAloudProviderType.HasValue)
        {
            return Dto(
                savedChoiceInEffect: false,
                warning: $"Saved Read aloud model \"{trimmedSavedModelId}\" is not in effect because its provider is missing. Home is using the browser voice.");
        }

        var provider = FindProvider(catalog, saved.ReadAloudProviderType.Value);
        if (provider is null)
        {
            return Dto(
                savedChoiceInEffect: false,
                warning: $"Saved Read aloud model \"{trimmedSavedModelId}\" is not in effect because its provider is disabled or removed on Models. Home is using the browser voice.");
        }

        var normalizedModelId = FindEnabledModelId(
            provider,
            saved.ReadAloudProviderType.Value,
            trimmedSavedModelId,
            ModelCapabilityEnum.Tts);
        if (normalizedModelId is null)
        {
            return Dto(
                savedChoiceInEffect: false,
                warning: $"Saved Read aloud model \"{trimmedSavedModelId}\" is not in effect because it is no longer enabled for text-to-speech on Models. Home is using the browser voice.");
        }

        var credentialName = GetCredentialName(catalog, provider.CredentialId);
        if (string.IsNullOrWhiteSpace(credentialName))
        {
            return Dto(
                savedChoiceInEffect: false,
                warning: $"Saved Read aloud model \"{trimmedSavedModelId}\" is not in effect because its credential is disabled or missing. Home is using the browser voice.");
        }

        return Dto(
            savedChoiceInEffect: true,
            warning: null,
            providerType: saved.ReadAloudProviderType.Value,
            provider: ToPipelineProvider(saved.ReadAloudProviderType.Value),
            modelId: normalizedModelId,
            credentialName: credentialName,
            voiceId: savedVoiceId);
    }

    private static EffectiveDictation ResolveDefaultDictation(VoiceProviderCatalog catalog)
    {
        foreach (var provider in catalog.Providers)
        {
            var credentialName = GetCredentialName(catalog, provider.CredentialId);
            if (string.IsNullOrWhiteSpace(credentialName))
                continue;

            var pipelineProvider = ToPipelineProvider(provider.ProviderType);
            foreach (var model in provider.EnabledModels ?? new List<EnabledModel>())
            {
                if (string.IsNullOrWhiteSpace(model.ModelId))
                    continue;

                if (!EnabledModelHelpers.IsCapabilityMatch(
                        EnabledModelHelpers.ParseCapability(model.Capability),
                        ModelCapabilityEnum.Stt))
                    continue;

                var normalizedModelId = EnabledModelHelpers.ToModelId(pipelineProvider, model.ModelId);
                if (string.IsNullOrWhiteSpace(normalizedModelId))
                    continue;

                return new EffectiveDictation(
                    provider.ProviderType,
                    pipelineProvider,
                    normalizedModelId,
                    credentialName,
                    UsesPlatformCredits: false);
            }
        }

        return PlatformDictation;
    }

    private static readonly EffectiveDictation PlatformDictation = new(
        LLMProviderTypesEnum.ElevenLabs,
        PlatformDictationProvider,
        PlatformDictationModelId,
        CredentialName: null,
        UsesPlatformCredits: true);

    private static TenantDictationSettingsDto ToDictationDto(
        bool enabled,
        EffectiveDictation model,
        bool? savedChoiceInEffect,
        string? warning,
        TenantVoiceSettings? saved) => new()
    {
        Enabled = enabled,
        ProviderType = model.ProviderType,
        Provider = model.Provider,
        ModelId = model.ModelId,
        CredentialName = model.CredentialName,
        UsesPlatformCredits = model.UsesPlatformCredits,
        SavedProviderType = saved?.DictationProviderType,
        SavedModelId = saved is null ? null : NormalizeOptionalValue(saved.DictationModelId),
        SavedUsesPlatformCredits = saved?.DictationUsesPlatformCredits,
        SavedChoiceInEffect = savedChoiceInEffect,
        Warning = warning,
    };

    private static bool MatchesSavedChoice(
        LLMProviderTypesEnum? savedProviderType,
        string? savedModelId,
        LLMProviderTypesEnum? requestedProviderType,
        string? requestedModelId)
    {
        if (!savedProviderType.HasValue
            || !requestedProviderType.HasValue
            || savedProviderType.Value != requestedProviderType.Value
            || string.IsNullOrWhiteSpace(savedModelId)
            || string.IsNullOrWhiteSpace(requestedModelId))
            return false;

        var pipelineProvider = ToPipelineProvider(savedProviderType.Value);
        var normalizedSaved = EnabledModelHelpers.ToModelId(pipelineProvider, savedModelId);
        var normalizedRequested = EnabledModelHelpers.ToModelId(pipelineProvider, requestedModelId);
        return !string.IsNullOrWhiteSpace(normalizedSaved)
            && string.Equals(normalizedSaved, normalizedRequested, StringComparison.OrdinalIgnoreCase);
    }

    private static TenantModelProvider? FindProvider(VoiceProviderCatalog catalog, LLMProviderTypesEnum providerType) =>
        catalog.Providers.FirstOrDefault(p => p.ProviderType == providerType);

    private static string? GetCredentialName(VoiceProviderCatalog catalog, Guid? credentialId) =>
        credentialId.HasValue && catalog.CredentialNames.TryGetValue(credentialId.Value, out var credential)
            ? credential.Name
            : null;

    private static string? FindEnabledModelId(
        TenantModelProvider provider,
        LLMProviderTypesEnum providerType,
        string requestedModelId,
        ModelCapabilityEnum capability)
    {
        var pipelineProvider = ToPipelineProvider(providerType);
        var normalizedRequested = EnabledModelHelpers.ToModelId(pipelineProvider, requestedModelId);
        if (string.IsNullOrWhiteSpace(normalizedRequested))
            return null;

        foreach (var model in provider.EnabledModels ?? new List<EnabledModel>())
        {
            if (string.IsNullOrWhiteSpace(model.ModelId))
                continue;

            if (!EnabledModelHelpers.IsCapabilityMatch(
                    EnabledModelHelpers.ParseCapability(model.Capability),
                    capability))
                continue;

            var normalizedModelId = EnabledModelHelpers.ToModelId(pipelineProvider, model.ModelId);
            if (string.Equals(normalizedModelId, normalizedRequested, StringComparison.OrdinalIgnoreCase))
                return normalizedModelId;
        }

        return null;
    }

    private static string ToPipelineProvider(LLMProviderTypesEnum providerType)
    {
        if (providerType == LLMProviderTypesEnum.Gemini)
            return "googlegemini";

        var description = GetEnumDescriptionUtil.GetEnumDescription(providerType).Trim();
        const string suffix = " provider";
        if (description.EndsWith(suffix, StringComparison.OrdinalIgnoreCase))
            description = description[..^suffix.Length];

        return description.Replace(" ", string.Empty).ToLowerInvariant();
    }

    private static string? NormalizeOptionalValue(string? value) =>
        string.IsNullOrWhiteSpace(value) ? null : value.Trim();
}
