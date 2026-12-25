using WorkspaceAPIs.Features.Corsair;
using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Services;

/// <summary>
/// Reads and mutates the per-user connector catalog and resolves the tools one
/// Home chat turn may call. Every read re-checks the platform, tenant, space and
/// credential rules, so a browser-supplied id can only select a tool the user
/// already has.
/// </summary>
public class UserToolService : IUserToolService
{
    private const string AutoApproval = "auto";
    private const string HumanApproval = "human";
    private const string BlockedApproval = "blocked";
    private const string CleanupPending = "cleanup_pending";
    private const int MaxLandingConnectorIds = 50;
    private const int MaxConnectAttempts = 5;
    private static readonly TimeSpan ConnectAttemptWindow = TimeSpan.FromMinutes(10);

    private static readonly JsonSerializerOptions ActionJsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        PropertyNameCaseInsensitive = true,
    };

    private readonly IUnitOfWork _unitOfWork;
    private readonly ILogger<UserToolService> _logger;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly IPlatformToolTenantService _platformToolTenantService;
    private readonly CorsairConfigRepository _corsairConfigRepository;
    private readonly CorsairIntegrationCatalogRepository _corsairIntegrationCatalogRepository;
    private readonly IVaultCredentialService _vaultCredentialService;
    private readonly ICorsairSidecarService _corsairSidecarService;

    public UserToolService(
        IUnitOfWork unitOfWork,
        ILogger<UserToolService> logger,
        ICurrentTenantService currentTenantService,
        IResourceUserAccessService resourceUserAccessService,
        IPlatformToolTenantService platformToolTenantService,
        CorsairConfigRepository corsairConfigRepository,
        CorsairIntegrationCatalogRepository corsairIntegrationCatalogRepository,
        IVaultCredentialService vaultCredentialService,
        ICorsairSidecarService corsairSidecarService)
    {
        _unitOfWork = unitOfWork;
        _logger = logger;
        _currentTenantService = currentTenantService;
        _resourceUserAccessService = resourceUserAccessService;
        _platformToolTenantService = platformToolTenantService;
        _corsairConfigRepository = corsairConfigRepository;
        _corsairIntegrationCatalogRepository = corsairIntegrationCatalogRepository;
        _vaultCredentialService = vaultCredentialService;
        _corsairSidecarService = corsairSidecarService;
    }

    public async Task<ServiceResponse<IEnumerable<ConnectorToolDto>>> GetConnectorsAsync(bool addedOnly = false)
    {
        var serviceResponse = ServiceResponse<IEnumerable<ConnectorToolDto>>.Create(
            "Failed to fetch connectors.",
            500);

        try
        {
            await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();

            var userId = _currentTenantService.CurrentUserId;
            var iconLookup = BuildIconLookup();
            var entries = await _unitOfWork.User_ToolRepo
                .GetByConditionAsync(w => w.UserId == userId)
                .ToListAsync();
            var platformTargets = await LoadUsablePlatformTargetsAsync();
            var customTargets = await LoadUsableCustomTargetsAsync();
            var targetByEntryId = BuildTargetByEntryId(entries, platformTargets, customTargets);
            var credentials = await LoadUsableCredentialsAsync(entries, targetByEntryId);
            var configuredTenantOAuthTypes = await LoadConfiguredTenantOAuthTypesAsync();

            var connectors = new List<ConnectorToolDto>();
            if (addedOnly)
            {
                foreach (var entry in entries.Where(w => w.IsActive))
                {
                    if (targetByEntryId.TryGetValue(entry.Id, out var target))
                    {
                        connectors.Add(BuildConnector(target, entry, credentials, iconLookup, configuredTenantOAuthTypes));
                    }
                }
            }
            else
            {
                var platformEntries = entries
                    .Where(w => w.PlatformToolId is not null)
                    .GroupBy(w => w.PlatformToolId!.Value)
                    .ToDictionary(group => group.Key, group => group.First());
                var customEntries = entries
                    .Where(w => w.ToolId is not null)
                    .GroupBy(w => w.ToolId!.Value)
                    .ToDictionary(group => group.Key, group => group.First());

                foreach (var target in platformTargets)
                {
                    platformEntries.TryGetValue(target.Id, out var entry);
                    connectors.Add(BuildConnector(target, entry, credentials, iconLookup, configuredTenantOAuthTypes));
                }

                foreach (var target in customTargets)
                {
                    customEntries.TryGetValue(target.Id, out var entry);
                    connectors.Add(BuildConnector(target, entry, credentials, iconLookup, configuredTenantOAuthTypes));
                }
            }

            return serviceResponse.Update(
                "Connectors retrieved successfully.",
                200,
                connectors.OrderBy(o => o.Name).ToList());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch connectors.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ConnectorToolDto>> AddConnectorAsync(AddConnectorDto addConnectorDto)
    {
        var serviceResponse = ServiceResponse<ConnectorToolDto>.Create("Failed to add connector.", 500);

        try
        {
            var hasPlatformTool = addConnectorDto.PlatformToolId is { } platformToolId && platformToolId != Guid.Empty;
            var hasCustomTool = addConnectorDto.ToolId is { } toolId && toolId != Guid.Empty;
            if (hasPlatformTool == hasCustomTool)
            {
                return serviceResponse.Update("Provide exactly one tool to add.", 400);
            }

            ConnectorTarget? target;
            if (hasPlatformTool)
            {
                target = await LoadUsablePlatformTargetAsync(addConnectorDto.PlatformToolId!.Value);
            }
            else
            {
                target = await LoadUsableCustomTargetAsync(addConnectorDto.ToolId!.Value);
            }

            if (target is null)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            var userId = _currentTenantService.CurrentUserId;
            var entry = await _unitOfWork.User_ToolRepo
                .GetByConditionAsync(w =>
                    w.UserId == userId &&
                    (hasPlatformTool ? w.PlatformToolId == addConnectorDto.PlatformToolId : w.ToolId == addConnectorDto.ToolId))
                .FirstOrDefaultAsync();

            if (entry is null)
            {
                entry = new User_Tool
                {
                    Id = Guid.NewGuid(),
                    UserId = userId,
                    PlatformToolId = addConnectorDto.PlatformToolId,
                    ToolId = addConnectorDto.ToolId,
                    Actions = ToJsonDocument(DefaultActions(target.Operations, target.IsCustom)),
                    IsActive = true,
                    CreatedByUserId = userId,
                    CreatedOn = DateTimeOffset.UtcNow,
                };
                await _unitOfWork.User_ToolRepo.InsertAsync(entry);
            }
            else
            {
                entry.IsActive = true;
                entry.Actions ??= ToJsonDocument(DefaultActions(target.Operations, target.IsCustom));
                _unitOfWork.User_ToolRepo.Update(entry);
            }

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            var credentials = await LoadUsableCredentialsAsync(
                [entry],
                new Dictionary<Guid, ConnectorTarget> { [entry.Id] = target });
            return serviceResponse.Update(
                "Connector added.",
                200,
                BuildConnector(
                    target,
                    entry,
                    credentials,
                    BuildIconLookup(),
                    await LoadConfiguredTenantOAuthTypesAsync()));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to add connector.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<bool>> RemoveConnectorAsync(Guid userToolId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to remove connector.", 500);

        try
        {
            var entry = await GetOwnedEntryAsync(userToolId);
            if (entry is null)
            {
                return serviceResponse.Update("Connector not found.", 404);
            }

            entry.IsActive = false;
            _unitOfWork.User_ToolRepo.Update(entry);

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            return serviceResponse.Update("Connector removed.", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to remove connector {UserToolId}.", userToolId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ConnectorToolDto>> UpdateConnectorActionsAsync(
        Guid userToolId,
        UpdateConnectorActionsDto updateConnectorActionsDto)
    {
        var serviceResponse = ServiceResponse<ConnectorToolDto>.Create("Failed to update connector actions.", 500);

        try
        {
            var entry = await GetOwnedEntryAsync(userToolId);
            if (entry is null)
            {
                return serviceResponse.Update("Connector not found.", 404);
            }

            var target = await LoadTargetAsync(entry);
            if (target is null)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            var actions = NormalizeActions(
                updateConnectorActionsDto.Actions,
                target.Operations,
                target.IsCustom);
            if (actions.Count == 0 || actions.All(action => action.Approval == BlockedApproval))
            {
                return serviceResponse.Update("Select at least one action.", 400);
            }

            entry.Actions = ToJsonDocument(actions);
            _unitOfWork.User_ToolRepo.Update(entry);

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            var credentials = await LoadUsableCredentialsAsync(
                [entry],
                new Dictionary<Guid, ConnectorTarget> { [entry.Id] = target });
            return serviceResponse.Update(
                "Connector actions updated.",
                200,
                BuildConnector(
                    target,
                    entry,
                    credentials,
                    BuildIconLookup(),
                    await LoadConfiguredTenantOAuthTypesAsync()));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to update actions for connector {UserToolId}.", userToolId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ConnectorConnectionDto>> ConnectConnectorAsync(
        ConnectConnectorDto connectConnectorDto)
    {
        var serviceResponse = ServiceResponse<ConnectorConnectionDto>.Create("Failed to connect tool.", 500);
        try
        {
            return await ConnectConnectorCoreAsync(connectConnectorDto);
        }
        catch (DbUpdateException ex)
        {
            _logger.LogWarning(ex, "Connector connect attempt conflicted with a concurrent change.");
            return serviceResponse.Update("Connection attempt changed concurrently. Retry.", 409);
        }
        catch (Exception ex) when (IsConnectorAccessDependencyFailure(ex))
        {
            _logger.LogWarning(ex, "Connector access check is unavailable.");
            return serviceResponse.Update("Connector access check is unavailable. Try again.", 503);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to connect tool.");
        }

        return serviceResponse;
    }

    private async Task<ServiceResponse<ConnectorConnectionDto>> ConnectConnectorCoreAsync(
        ConnectConnectorDto connectConnectorDto)
    {
        var serviceResponse = ServiceResponse<ConnectorConnectionDto>.Create("Failed to connect tool.", 500);
        var method = connectConnectorDto.Method.Trim().ToLowerInvariant();
        var hasPlatformTool = connectConnectorDto.PlatformToolId is { } platformToolId && platformToolId != Guid.Empty;
        var hasCustomTool = connectConnectorDto.ToolId is { } toolId && toolId != Guid.Empty;
        if (hasPlatformTool == hasCustomTool)
        {
            return serviceResponse.Update("Provide exactly one tool to connect.", 400);
        }

        if (method is not ("oauth_2" or "api_key" or "bot_token" or "none"))
        {
            return serviceResponse.Update("Unsupported authentication method.", 400);
        }

        var target = hasPlatformTool
            ? await LoadUsablePlatformTargetAsync(connectConnectorDto.PlatformToolId!.Value)
            : await LoadUsableCustomTargetAsync(connectConnectorDto.ToolId!.Value);
        if (target is null)
        {
            return serviceResponse.Update("Tool not found.", 404);
        }

        var credentialType = default(VaultCredentialTypesEnum);
        Guid? tenantAppId = null;
        object? keyCredentialData = null;
        if (target.NoCredentialRequired)
        {
            if (method != "none" || connectConnectorDto.Data is not null)
            {
                return serviceResponse.Update("This tool does not require credentials.", 400);
            }
        }
        else
        {
            if (target.CredentialType is null ||
                !Enum.TryParse(target.CredentialType, true, out credentialType))
            {
                return serviceResponse.Update("Unsupported credential type.", 400);
            }

            var supportsOAuth = PersonalConnectorPluginResolver.ResolveOAuthPlugin(credentialType, _corsairConfigRepository) is not null;
            var supportsApiKey = target.IsCustom || PersonalConnectorPluginResolver.SupportsApiKey(credentialType, _corsairConfigRepository);
            if ((method == "oauth_2" && !supportsOAuth) ||
                (method is "api_key" or "bot_token" && !supportsApiKey) ||
                (method == "none"))
            {
                return serviceResponse.Update("Unsupported authentication method.", 400);
            }
            if (method is "api_key" or "bot_token" && connectConnectorDto.Data is null)
            {
                return serviceResponse.Update("Credential data is required.", 400);
            }
            if (method is "api_key" or "bot_token")
            {
                var fields = PersonalConnectorCredentialSchema.GetFields(
                    target.IsCustom,
                    target.AuthenticationType,
                    credentialType);
                if (!PersonalConnectorCredentialSchema.TryParseFields(
                        fields,
                        connectConnectorDto.Data,
                        out var keyValues,
                        out var validationError))
                {
                    return serviceResponse.Update(validationError, 400);
                }

                keyCredentialData = PersonalConnectorCredentialSchema.BuildCredentialData(
                    target.IsCustom,
                    target.AuthenticationType,
                    keyValues);
            }

            tenantAppId = method == "oauth_2"
                ? await GetUniqueTenantOAuthAppIdAsync(credentialType)
                : null;
            if (method == "oauth_2" && tenantAppId is null)
            {
                return serviceResponse.Update("oauth_app_missing", 400);
            }
        }

        var userId = _currentTenantService.CurrentUserId;
        var existingEntry = await _unitOfWork.User_ToolRepo
            .GetByConditionAsync(w =>
                w.UserId == userId &&
                (hasPlatformTool ? w.PlatformToolId == connectConnectorDto.PlatformToolId : w.ToolId == connectConnectorDto.ToolId))
            .FirstOrDefaultAsync();
        var attempt = existingEntry is null
            ? null
            : await _unitOfWork.ConnectorConnectAttemptRepo
                .GetByConditionAsync(item => item.UserToolId == existingEntry.Id && item.UserId == userId)
                .FirstOrDefaultAsync();
        var now = DateTimeOffset.UtcNow;
        if (existingEntry is not null &&
            attempt is not null &&
            !await TryCompletePendingCleanupAsync(existingEntry, attempt))
        {
            return UpdateCleanupPending(
                serviceResponse,
                existingEntry.Id,
                "Previous credential cleanup could not be completed. Retry.");
        }

        if (attempt is not null &&
            now - attempt.WindowStartedOn < ConnectAttemptWindow &&
            attempt.AttemptCount >= MaxConnectAttempts)
        {
            return serviceResponse.Update("Too many connection attempts. Try again later.", 429);
        }

        if (method != "none" && attempt is not null)
        {
            var attemptId = attempt.Id;
            _unitOfWork.ConnectorConnectAttemptRepo.Detach(attempt);
            var windowStart = now - ConnectAttemptWindow;
            var reserved = await _unitOfWork.ConnectorConnectAttemptRepo
                .GetByConditionAsync(item =>
                    item.Id == attemptId &&
                    (item.WindowStartedOn <= windowStart || item.AttemptCount < MaxConnectAttempts))
                .ExecuteUpdateAsync(setters => setters
                    .SetProperty(item => item.AttemptCount, item =>
                        item.WindowStartedOn <= windowStart ? 1 : item.AttemptCount + 1)
                    .SetProperty(item => item.WindowStartedOn, item =>
                        item.WindowStartedOn <= windowStart ? now : item.WindowStartedOn)
                    .SetProperty(item => item.LastAttemptOn, now)
                    .SetProperty(item => item.UpdatedOn, now));
            if (reserved == 0)
            {
                return serviceResponse.Update("Too many connection attempts. Try again later.", 429);
            }

            attempt = await _unitOfWork.ConnectorConnectAttemptRepo
                .GetByConditionAsync(item => item.Id == attemptId)
                .FirstOrDefaultAsync()
                ?? throw new InvalidOperationException("The connector attempt disappeared.");
        }

        var isNewEntry = existingEntry is null;
        var entry = existingEntry;
        if (entry is null)
        {
            entry = new User_Tool
            {
                Id = Guid.NewGuid(),
                UserId = userId,
                PlatformToolId = hasPlatformTool ? connectConnectorDto.PlatformToolId : null,
                ToolId = hasCustomTool ? connectConnectorDto.ToolId : null,
                Actions = ToJsonDocument(DefaultActions(target.Operations, target.IsCustom)),
                IsActive = false,
                CreatedByUserId = userId,
                CreatedOn = now,
            };
            await _unitOfWork.User_ToolRepo.InsertAsync(entry);
        }
        else
        {
            entry.Actions ??= ToJsonDocument(DefaultActions(target.Operations, target.IsCustom));
            _unitOfWork.User_ToolRepo.Update(entry);
        }

        if (target.NoCredentialRequired)
        {
            var previousCredentialId = entry.CredentialId;
            var previousNoCredentialPendingId = attempt?.PendingCredentialId;
            entry.CredentialId = null;
            entry.AuthMethod = "none";
            entry.SourceTenantCredentialId = null;
            entry.ConnectionErrorCode = null;
            entry.ConnectionErrorOn = null;
            entry.IsActive = true;
            _unitOfWork.User_ToolRepo.Update(entry);
            if (attempt is not null)
            {
                attempt.AuthMethod = "none";
                attempt.SourceTenantCredentialId = null;
                attempt.Status = "consumed";
                attempt.PendingCredentialId = null;
                attempt.ConnectUrl = null;
                attempt.ExpiresAt = null;
                attempt.FailureCode = null;
                attempt.UpdatedOn = now;
                _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
            }
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }
            var failedNoCredentialCleanup = await DeleteStaleCredentialsAsync(entry.Id, previousCredentialId, previousNoCredentialPendingId);
            if (failedNoCredentialCleanup.Count > 0)
            {
                await RecordCleanupPendingAsync(entry, attempt, failedNoCredentialCleanup);
                return UpdateCleanupPending(
                    serviceResponse,
                    entry.Id,
                    "Connector connected, but the previous credential cleanup is pending.");
            }
            return serviceResponse.Update(
                "Connector is ready.",
                200,
                new ConnectorConnectionDto { UserToolId = entry.Id, State = "Connected" });
        }

        var newAttempt = attempt is null;
        var previousPendingCredentialId = attempt?.PendingCredentialId;
        var pendingCredentialExists = attempt?.PendingCredentialId is { } pendingId &&
            await _unitOfWork.VaultCredentialRepo
                .GetByConditionAsync(item =>
                    item.Id == pendingId &&
                    item.TenantId == _currentTenantService.CurrentTenantId &&
                    item.Scope == VaultCredentialScopeEnum.User &&
                    item.CreatedByUserId == _currentTenantService.CurrentUserId &&
                    item.Type == credentialType &&
                    !item.IsDisabled)
                .IgnoreQueryFilters()
                .AnyAsync();
        var canReusePendingOAuth = method == "oauth_2" &&
                                  attempt?.AuthMethod == method &&
                                  (attempt.Status is "pending" or "failed") &&
                                  attempt.PendingCredentialId.HasValue &&
                                  pendingCredentialExists;
        Guid? reusableExistingCredentialId = null;
        if (method == "oauth_2" &&
            entry.CredentialId is { } existingCredentialId &&
            string.Equals(entry.AuthMethod, method, StringComparison.OrdinalIgnoreCase))
        {
            if (await IsUsablePersonalCredentialAsync(existingCredentialId, credentialType))
            {
                reusableExistingCredentialId = existingCredentialId;
            }
            else
            {
                entry.CredentialId = null;
                _unitOfWork.User_ToolRepo.Update(entry);
            }
        }
        var credentialId = reusableExistingCredentialId
            ?? (canReusePendingOAuth
                ? attempt!.PendingCredentialId!.Value
                : Guid.NewGuid());
        var stalePendingCredentialId = previousPendingCredentialId is { } previousPending &&
                                       previousPending != credentialId &&
                                       previousPending != entry.CredentialId
            ? previousPending
            : (Guid?)null;

        if (attempt is null)
        {
            attempt = new ConnectorConnectAttempt
            {
                Id = Guid.NewGuid(),
                UserId = _currentTenantService.CurrentUserId,
                UserToolId = entry.Id,
                WindowStartedOn = now,
                AttemptCount = 1,
                LastAttemptOn = now,
                UpdatedOn = now,
            };
            await _unitOfWork.ConnectorConnectAttemptRepo.InsertAsync(attempt);
        }

        attempt.AuthMethod = method;
        attempt.SourceTenantCredentialId = tenantAppId;
        attempt.PendingCredentialId = method == "oauth_2" ? credentialId : null;
        attempt.Status = "pending";
        attempt.ConnectUrl = null;
        attempt.ExpiresAt = null;
        attempt.FailureCode = null;
        attempt.LastAttemptOn = now;
        attempt.UpdatedOn = now;
        if (!newAttempt)
        {
            _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
        }

        if (!await _unitOfWork.SaveAsync())
        {
            return serviceResponse;
        }

        var staleCleanup = await DeleteStaleCredentialsAsync(entry.Id, stalePendingCredentialId);
        if (staleCleanup.Count > 0)
        {
            await RecordCleanupPendingAsync(entry, attempt, staleCleanup);
            return UpdateCleanupPending(
                serviceResponse,
                entry.Id,
                "Connector cleanup is pending. Retry connect or disconnect.");
        }

        if (method == "oauth_2")
        {
            ServiceResponse<PersonalVaultCredentialDto> created;
            if (canReusePendingOAuth || entry.CredentialId == credentialId)
            {
                var link = await _vaultCredentialService.CreatePersonalOAuthConnectLinkAsync(credentialId);
                created = ServiceResponse<PersonalVaultCredentialDto>.Create(
                    link.Message ?? "Failed to create OAuth link.",
                    link.StatusCode);
                if (link.StatusCode is >= 200 and < 300 && link.Data is not null)
                {
                    created.Update(
                        link.Message ?? "OAuth link created.",
                        link.StatusCode,
                        new PersonalVaultCredentialDto
                        {
                            Id = credentialId,
                            Name = $"Home connector {entry.Id:N}",
                            Type = credentialType,
                            OAuthConnectUrl = link.Data.ConnectUrl,
                        });
                }
            }
            else
            {
                created = await _vaultCredentialService.CreatePersonalVaultCredentialAsync(new PersonalVaultCredentialDto
                {
                    Id = credentialId,
                    Name = $"Home connector {entry.Id:N} {credentialId:N}",
                    Type = credentialType,
                });
            }

            if (created.StatusCode is < 200 or >= 300 || string.IsNullOrWhiteSpace(created.Data?.OAuthConnectUrl))
            {
                var failureCode = ResolveOAuthConnectFailureCode(created.Message, created.StatusCode);
                if (isNewEntry)
                {
                    var failedRollback = await DeleteStaleCredentialsAsync(entry.Id, credentialId);
                    if (failedRollback.Count > 0)
                    {
                        await RecordCleanupPendingAsync(entry, attempt, failedRollback);
                        return UpdateCleanupPending(
                            serviceResponse,
                            entry.Id,
                            "Credential cleanup is pending. Retry connect or disconnect.");
                    }
                    await DeleteNewEntryAsync(entry, attempt);
                }
                else
                {
                    attempt.Status = "failed";
                    attempt.FailureCode = failureCode;
                    attempt.ConnectUrl = null;
                    attempt.ExpiresAt = null;
                    attempt.UpdatedOn = DateTimeOffset.UtcNow;
                    _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
                    await _unitOfWork.SaveAsync();
                }
                return serviceResponse.Update(created.Message ?? failureCode, created.StatusCode is >= 400 and < 600 ? created.StatusCode : 502);
            }

            attempt.ConnectUrl = created.Data.OAuthConnectUrl;
            attempt.ExpiresAt = DateTimeOffset.UtcNow.AddMinutes(10);
            attempt.UpdatedOn = DateTimeOffset.UtcNow;
            _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }
            return serviceResponse.Update(
                "OAuth consent is pending.",
                200,
                new ConnectorConnectionDto
                {
                    UserToolId = entry.Id,
                    State = "Pending",
                    ConnectUrl = created.Data.OAuthConnectUrl,
                });
        }

        var oldCredentialId = entry.CredentialId;
        var keyCredential = await _vaultCredentialService.CreatePersonalVaultCredentialAsync(new PersonalVaultCredentialDto
        {
            Id = credentialId,
            Name = $"Home connector {entry.Id:N} {credentialId:N}",
            Type = credentialType,
            Data = keyCredentialData,
        });
        if (keyCredential.StatusCode is < 200 or >= 300 || keyCredential.Data is null)
        {
            var failedRollback = await DeleteStaleCredentialsAsync(entry.Id, credentialId);
            if (failedRollback.Count > 0)
            {
                await RecordCleanupPendingAsync(entry, attempt, failedRollback);
                return UpdateCleanupPending(
                    serviceResponse,
                    entry.Id,
                    "Credential cleanup is pending. Retry connect or disconnect.");
            }
            if (isNewEntry)
            {
                await DeleteNewEntryAsync(entry, attempt);
            }
            else
            {
                attempt.Status = "failed";
                attempt.FailureCode = "credential_mirror_failed";
                attempt.ConnectUrl = null;
                attempt.ExpiresAt = null;
                attempt.UpdatedOn = DateTimeOffset.UtcNow;
                _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
                await _unitOfWork.SaveAsync();
            }
            return serviceResponse.Update(keyCredential.Message ?? "Credential could not be connected.", keyCredential.StatusCode);
        }

        entry.CredentialId = keyCredential.Data.Id;
        entry.AuthMethod = method;
        entry.SourceTenantCredentialId = null;
        entry.ConnectionErrorCode = null;
        entry.ConnectionErrorOn = null;
        entry.IsActive = true;
        _unitOfWork.User_ToolRepo.Update(entry);
        attempt.Status = "consumed";
        attempt.PendingCredentialId = null;
        attempt.ConnectUrl = null;
        attempt.ExpiresAt = null;
        attempt.FailureCode = null;
        attempt.UpdatedOn = DateTimeOffset.UtcNow;
        _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
        if (!await _unitOfWork.SaveAsync())
        {
            await DeleteReplacedCredentialAsync(keyCredential.Data.Id, entry.Id);
            return serviceResponse;
        }

        var failedCleanup = await DeleteStaleCredentialsAsync(entry.Id, oldCredentialId, previousPendingCredentialId);
        if (failedCleanup.Count > 0)
        {
            await RecordCleanupPendingAsync(entry, attempt, failedCleanup);
            return UpdateCleanupPending(
                serviceResponse,
                entry.Id,
                "Connector connected, but the previous credential cleanup is pending.");
        }

        return serviceResponse.Update(
            "Connector connected.",
            200,
            new ConnectorConnectionDto { UserToolId = entry.Id, State = "Connected" });
    }

    public async Task<ServiceResponse<ConnectorConnectionDto>> GetConnectorConnectionAsync(Guid userToolId)
    {
        var serviceResponse = ServiceResponse<ConnectorConnectionDto>.Create("Failed to get connection status.", 500);
        var entry = await GetOwnedEntryAsync(userToolId);
        if (entry is null)
        {
            return serviceResponse.Update("Connector not found.", 404);
        }

        var attempt = await _unitOfWork.ConnectorConnectAttemptRepo
            .GetByConditionAsync(item => item.UserToolId == entry.Id && item.UserId == _currentTenantService.CurrentUserId)
            .FirstOrDefaultAsync();
        if (attempt is not null && !await TryCompletePendingCleanupAsync(entry, attempt))
        {
            return UpdateCleanupPending(serviceResponse, entry.Id, "Connector cleanup is pending.");
        }
        var now = DateTimeOffset.UtcNow;
        var target = await LoadTargetAsync(entry);
        var credentials = target is null || target.NoCredentialRequired
            ? new Dictionary<Guid, VaultCredential>()
            : await LoadUsableCredentialsAsync(
                [entry],
                new Dictionary<Guid, ConnectorTarget> { [entry.Id] = target });
        var hasCurrentNonOAuthCredential = entry.CredentialId is { } currentCredentialId &&
                                           credentials.ContainsKey(currentCredentialId) &&
                                           !string.IsNullOrWhiteSpace(entry.AuthMethod) &&
                                           !string.Equals(entry.AuthMethod, "oauth_2", StringComparison.OrdinalIgnoreCase);

        if (attempt?.PendingCredentialId is { } pendingCredentialId &&
            (attempt.Status == "pending" ||
             (attempt.Status == "failed" && !hasCurrentNonOAuthCredential)))
        {
            if (attempt.Status == "failed" && !string.IsNullOrWhiteSpace(attempt.FailureCode))
            {
                return serviceResponse.Update(
                    "Connector connection failed.",
                    200,
                    new ConnectorConnectionDto
                    {
                        UserToolId = entry.Id,
                        State = "NotConnected",
                        ErrorCode = attempt.FailureCode,
                    });
            }

            if (attempt.ExpiresAt is { } expiresAt && expiresAt <= now)
            {
                attempt.Status = "failed";
                attempt.FailureCode = "oauth_expired";
                attempt.ConnectUrl = null;
                attempt.UpdatedOn = now;
                _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
                await _unitOfWork.SaveAsync();
                return serviceResponse.Update(
                    "OAuth consent expired.",
                    200,
                    new ConnectorConnectionDto
                    {
                        UserToolId = entry.Id,
                        State = "NotConnected",
                        ErrorCode = "oauth_expired",
                    });
            }

            if (attempt.Status == "pending")
            {
                if (!await IsUsableSourceTenantAppAsync(attempt.SourceTenantCredentialId, target))
                {
                    attempt.Status = "failed";
                    attempt.FailureCode = "oauth_app_missing";
                    attempt.ConnectUrl = null;
                    attempt.ExpiresAt = null;
                    attempt.UpdatedOn = now;
                    _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
                    entry.ConnectionErrorCode = "oauth_app_missing";
                    entry.ConnectionErrorOn = now;
                    _unitOfWork.User_ToolRepo.Update(entry);
                    await _unitOfWork.SaveAsync();
                    return serviceResponse.Update(
                        "Connector OAuth app is unavailable.",
                        200,
                        new ConnectorConnectionDto
                        {
                            UserToolId = entry.Id,
                            State = "ReconnectNeeded",
                            ErrorCode = "oauth_app_missing",
                        });
                }

                var status = await _vaultCredentialService.GetPersonalOAuthConnectionStatusAsync(pendingCredentialId);
                if (status.StatusCode is >= 200 and < 300 && status.Data?.Connected == true)
                {
                    var credential = await _unitOfWork.VaultCredentialRepo
                        .GetByConditionAsync(item =>
                            item.Id == pendingCredentialId &&
                            item.TenantId == _currentTenantService.CurrentTenantId &&
                            item.Scope == VaultCredentialScopeEnum.User &&
                            item.CreatedByUserId == _currentTenantService.CurrentUserId)
                        .IgnoreQueryFilters()
                        .FirstOrDefaultAsync();
                    if (credential is not null &&
                        target is not null &&
                        !target.NoCredentialRequired &&
                        IsUsableCredential(credential, target.CredentialType))
                    {
                        var previousCredentialId = entry.CredentialId;
                        entry.CredentialId = credential.Id;
                        entry.AuthMethod = attempt.AuthMethod;
                        entry.SourceTenantCredentialId = attempt.SourceTenantCredentialId;
                        entry.ConnectionErrorCode = null;
                        entry.ConnectionErrorOn = null;
                        entry.IsActive = true;
                        _unitOfWork.User_ToolRepo.Update(entry);
                        attempt.SourceTenantCredentialId = null;
                        attempt.Status = "consumed";
                        attempt.PendingCredentialId = null;
                        attempt.ConnectUrl = null;
                        attempt.ExpiresAt = null;
                        attempt.FailureCode = null;
                        attempt.UpdatedOn = now;
                        _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
                        if (!await _unitOfWork.SaveAsync())
                        {
                            return serviceResponse;
                        }
                        var failedCleanup = await DeleteStaleCredentialsAsync(
                            entry.Id,
                            previousCredentialId == credential.Id ? null : previousCredentialId);
                        if (failedCleanup.Count > 0)
                        {
                            await RecordCleanupPendingAsync(entry, attempt, failedCleanup);
                            return UpdateCleanupPending(
                                serviceResponse,
                                entry.Id,
                                "Connector connected, but the previous credential cleanup is pending.");
                        }
                        return serviceResponse.Update(
                            "Connector connected.",
                            200,
                            new ConnectorConnectionDto { UserToolId = entry.Id, State = "Connected" });
                    }
                }
            }

            if (attempt.Status == "failed")
            {
                return serviceResponse.Update(
                    "Connector connection failed.",
                    200,
                    new ConnectorConnectionDto
                    {
                        UserToolId = entry.Id,
                        State = "NotConnected",
                        ErrorCode = attempt.FailureCode,
                    });
            }

            return serviceResponse.Update(
                "OAuth consent is pending.",
                200,
                new ConnectorConnectionDto
                {
                    UserToolId = entry.Id,
                    State = "Pending",
                    ErrorCode = attempt.FailureCode,
                });
        }

        if (entry.CredentialId is { } credentialId &&
            string.Equals(entry.AuthMethod, "oauth_2", StringComparison.OrdinalIgnoreCase) &&
            credentials.ContainsKey(credentialId))
        {
            if (!await IsUsableSourceTenantAppAsync(entry.SourceTenantCredentialId, target))
            {
                if (!string.Equals(entry.ConnectionErrorCode, "oauth_app_missing", StringComparison.OrdinalIgnoreCase) ||
                    entry.ConnectionErrorOn is null)
                {
                    entry.ConnectionErrorCode = "oauth_app_missing";
                    entry.ConnectionErrorOn = now;
                    _unitOfWork.User_ToolRepo.Update(entry);
                    if (!await _unitOfWork.SaveAsync())
                    {
                        return serviceResponse;
                    }
                }
                return serviceResponse.Update(
                    "Connector OAuth app is unavailable.",
                    200,
                    new ConnectorConnectionDto
                    {
                        UserToolId = entry.Id,
                        State = "ReconnectNeeded",
                        ErrorCode = "oauth_app_missing",
                    });
            }

            var status = await _vaultCredentialService.GetPersonalOAuthConnectionStatusAsync(credentialId);
            if (status.StatusCode is >= 200 and < 300 && status.Data?.Connected == true)
            {
                var changed = false;
                if (entry.IsActive != true ||
                    entry.ConnectionErrorCode is not null ||
                    entry.ConnectionErrorOn is not null)
                {
                    entry.IsActive = true;
                    entry.ConnectionErrorCode = null;
                    entry.ConnectionErrorOn = null;
                    _unitOfWork.User_ToolRepo.Update(entry);
                    changed = true;
                }
                if (attempt is not null &&
                    string.Equals(attempt.AuthMethod, "oauth_2", StringComparison.OrdinalIgnoreCase) &&
                    attempt.Status is not "pending" and not "failed")
                {
                    attempt.SourceTenantCredentialId = null;
                    attempt.Status = "consumed";
                    attempt.PendingCredentialId = null;
                    attempt.ConnectUrl = null;
                    attempt.ExpiresAt = null;
                    attempt.FailureCode = null;
                    attempt.UpdatedOn = now;
                    _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
                    changed = true;
                }
                if (changed && !await _unitOfWork.SaveAsync())
                {
                    return serviceResponse;
                }

                return serviceResponse.Update(
                    "Connector connected.",
                    200,
                    new ConnectorConnectionDto { UserToolId = entry.Id, State = "Connected" });
            }
        }

        if (target is null)
        {
            return serviceResponse.Update(
                "Connector connection state retrieved.",
                200,
                new ConnectorConnectionDto { UserToolId = entry.Id, State = "NotConnected", ErrorCode = entry.ConnectionErrorCode });
        }

        if (target.NoCredentialRequired)
        {
            var noCredentialState = !string.IsNullOrWhiteSpace(entry.ConnectionErrorCode)
                ? "ReconnectNeeded"
                : entry.IsActive ? "Connected" : "NotConnected";
            return serviceResponse.Update(
                "Connector connection state retrieved.",
                200,
                new ConnectorConnectionDto { UserToolId = entry.Id, State = noCredentialState, ErrorCode = entry.ConnectionErrorCode });
        }

        var hasUsableCredential = entry.CredentialId is { } usableCredentialId && credentials.ContainsKey(usableCredentialId);
        var isOAuth = string.Equals(entry.AuthMethod, "oauth_2", StringComparison.OrdinalIgnoreCase);
        var state = !string.IsNullOrWhiteSpace(entry.ConnectionErrorCode)
            ? "ReconnectNeeded"
            : hasUsableCredential && !string.IsNullOrWhiteSpace(entry.AuthMethod) && !isOAuth
                ? "Connected"
                : entry.CredentialId.HasValue || isOAuth
                    ? "ReconnectNeeded"
                    : "NotConnected";
        return serviceResponse.Update(
            "Connector connection state retrieved.",
            200,
            new ConnectorConnectionDto { UserToolId = entry.Id, State = state, ErrorCode = entry.ConnectionErrorCode });
    }

    public async Task<ServiceResponse<bool>> DisconnectConnectorAsync(Guid userToolId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to disconnect connector.", 500);
        var entry = await GetOwnedEntryAsync(userToolId);
        if (entry is null)
        {
            return serviceResponse.Update("Connector not found.", 404);
        }

        var attempt = await _unitOfWork.ConnectorConnectAttemptRepo
            .GetByConditionAsync(item => item.UserToolId == entry.Id && item.UserId == _currentTenantService.CurrentUserId)
            .FirstOrDefaultAsync();
        var credentialIds = new Guid?[] { entry.CredentialId, attempt?.PendingCredentialId }
            .Concat(GetPendingCleanupIds(attempt).Select(id => (Guid?)id))
            .Where(id => id is { } value && value != Guid.Empty)
            .Select(id => id!.Value)
            .Distinct()
            .ToList();
        var failedCredentialIds = new List<Guid>();
        int? failureStatusCode = null;
        foreach (var credentialId in credentialIds)
        {
            var deleted = await _vaultCredentialService.DeletePersonalVaultCredentialAsync(
                credentialId,
                clearConnectorReferences: false);
            if (deleted.StatusCode is (< 200 or >= 300) and not 404)
            {
                failedCredentialIds.Add(credentialId);
                failureStatusCode ??= deleted.StatusCode;
                continue;
            }

            if (entry.CredentialId == credentialId)
            {
                entry.CredentialId = null;
            }
            if (attempt?.PendingCredentialId == credentialId)
            {
                attempt.PendingCredentialId = null;
            }
        }
        if (failedCredentialIds.Count > 0)
        {
            if (attempt is not null)
            {
                attempt.PendingCleanupCredentialIds = [];
                attempt.PendingCredentialId = null;
            }
            await RecordCleanupPendingAsync(entry, attempt, failedCredentialIds);
            return serviceResponse.Update(
                "Connection cleanup could not be completed. Retry disconnect.",
                failureStatusCode is >= 400 and < 600 ? failureStatusCode.Value : 502);
        }

        entry.CredentialId = null;
        entry.AuthMethod = null;
        entry.SourceTenantCredentialId = null;
        entry.ConnectionErrorCode = null;
        entry.ConnectionErrorOn = null;
        await UpdateEntryAfterCredentialCleanupAsync(entry);
        if (attempt is not null)
        {
            attempt.SourceTenantCredentialId = null;
            attempt.Status = "consumed";
            attempt.PendingCredentialId = null;
            attempt.PendingCleanupCredentialIds = [];
            attempt.ConnectUrl = null;
            attempt.ExpiresAt = null;
            attempt.FailureCode = null;
            attempt.UpdatedOn = DateTimeOffset.UtcNow;
            _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
        }

        return await _unitOfWork.SaveAsync()
            ? serviceResponse.Update("Connector disconnected.", 200, true)
            : serviceResponse;
    }

    public async Task<IReadOnlyList<ResolvedConnectorTool>> ResolveHomeChatConnectorsAsync(
        IEnumerable<Guid>? connectorIds,
        IEnumerable<Guid>? mentionedConnectorIds)
    {
        var mentionedIds = (mentionedConnectorIds ?? [])
            .Where(id => id != Guid.Empty)
            .Distinct()
            .ToList();
        var mentionedIdSet = mentionedIds.ToHashSet();
        var requestedIds = mentionedIds
            .Concat((connectorIds ?? []).Where(id => id != Guid.Empty && !mentionedIdSet.Contains(id)))
            .Take(MaxLandingConnectorIds)
            .ToList();
        if (requestedIds.Count == 0)
        {
            return [];
        }

        var userId = _currentTenantService.CurrentUserId;
        var entries = await _unitOfWork.User_ToolRepo
            .GetByConditionAsync(w =>
                requestedIds.Contains(w.Id) &&
                w.UserId == userId &&
                w.IsActive)
            .ToListAsync();
        if (entries.Count == 0)
        {
            return [];
        }

        var platformTargets = await LoadUsablePlatformTargetsAsync(
            entries.Where(w => w.PlatformToolId is not null).Select(w => w.PlatformToolId!.Value).ToList());
        var customTargets = await LoadUsableCustomTargetsAsync(
            entries.Where(w => w.ToolId is not null).Select(w => w.ToolId!.Value).ToList());
        var targetByEntryId = BuildTargetByEntryId(entries, platformTargets, customTargets);
        var credentials = await LoadUsableCredentialsAsync(entries, targetByEntryId);
        var oauthEntries = entries
            .Where(entry =>
                targetByEntryId.ContainsKey(entry.Id) &&
                string.IsNullOrWhiteSpace(entry.ConnectionErrorCode) &&
                string.Equals(entry.AuthMethod, "oauth_2", StringComparison.OrdinalIgnoreCase))
            .ToList();
        var sourceAppIds = oauthEntries
            .Where(entry => entry.CredentialId is not null && entry.SourceTenantCredentialId is not null)
            .Select(entry => entry.SourceTenantCredentialId!.Value)
            .Distinct()
            .ToList();
        var sourceTenantCredentialTypes = await LoadUsableTenantCredentialTypesAsync(sourceAppIds);
        var oauthChecks = oauthEntries
            .Select(entry =>
            {
                if (entry.CredentialId is not { } credentialId ||
                    !credentials.ContainsKey(credentialId) ||
                    !targetByEntryId.TryGetValue(entry.Id, out var target) ||
                    !IsUsableSourceTenantApp(entry.SourceTenantCredentialId, target, sourceTenantCredentialTypes) ||
                    string.IsNullOrWhiteSpace(target.CredentialType) ||
                    !Enum.TryParse<VaultCredentialTypesEnum>(target.CredentialType, true, out var credentialType))
                {
                    return (CredentialId: (Guid?)null, PluginInstance: (string?)null);
                }

                var plugin = PersonalConnectorPluginResolver.ResolveOAuthPlugin(credentialType, _corsairConfigRepository);
                return string.IsNullOrWhiteSpace(plugin)
                    ? (CredentialId: (Guid?)null, PluginInstance: (string?)null)
                    : (CredentialId: credentialId, PluginInstance: (string?)CorsairPluginResolver.ToPluginInstance(plugin, credentialId));
            })
            .Where(check => check.CredentialId is not null && check.PluginInstance is not null)
            .ToList();
        var oauthStatuses = oauthChecks.Count == 0
            ? Array.Empty<(Guid CredentialId, bool Connected)>()
            : await Task.WhenAll(oauthChecks.Select(async check =>
            {
                var status = await _corsairSidecarService.GetScopedConnectionStatusAsync(
                    check.CredentialId!.Value,
                    check.PluginInstance!);
                return (CredentialId: check.CredentialId.Value, Connected: status?.Connected == true);
            }));
        var usableOAuthCredentialIds = oauthStatuses
            .Where(status => status.Connected)
            .Select(status => status.CredentialId)
            .ToHashSet();

        var resolved = new List<ResolvedConnectorTool>();
        foreach (var entry in entries)
        {
            if (!targetByEntryId.TryGetValue(entry.Id, out var target) ||
                !string.IsNullOrWhiteSpace(entry.ConnectionErrorCode))
            {
                continue;
            }

            if (string.Equals(entry.AuthMethod, "oauth_2", StringComparison.OrdinalIgnoreCase) &&
                (entry.CredentialId is not { } oauthCredentialId ||
                 !usableOAuthCredentialIds.Contains(oauthCredentialId)))
            {
                continue;
            }

            VaultCredential? credential = null;
            if (!string.IsNullOrWhiteSpace(target.CredentialType))
            {
                if (entry.CredentialId is not { } credentialId ||
                    string.IsNullOrWhiteSpace(entry.AuthMethod) ||
                    !credentials.TryGetValue(credentialId, out credential))
                {
                    continue;
                }
            }

            // IMPORTANT NOTE: blocked actions stay in storage so the catalog
            // remembers them, but they never reach a turn.
            var actions = NormalizeActions(ReadActions(entry.Actions), target.Operations, target.IsCustom)
                .Where(action => action.Approval != BlockedApproval)
                .ToList();
            if (actions.Count == 0)
            {
                continue;
            }

            resolved.Add(new ResolvedConnectorTool
            {
                UserToolId = entry.Id,
                ToolId = target.Id,
                Type = target.Type,
                Name = target.Name,
                Source = target.Type == ComponentTypeEnum.Platform ? "platform" : "custom",
                CredentialId = credential?.Id,
                CredentialName = credential?.Name,
                CredentialType = target.CredentialType,
                IsPersonalCredential = credential?.Scope == VaultCredentialScopeEnum.User,
                IsMentioned = mentionedIdSet.Contains(entry.Id),
                Actions = actions,
            });
        }

        return resolved;
    }

    private async Task<User_Tool?> GetOwnedEntryAsync(Guid userToolId) =>
        await _unitOfWork.User_ToolRepo
            .GetByConditionAsync(w =>
                w.Id == userToolId &&
                w.UserId == _currentTenantService.CurrentUserId)
            .FirstOrDefaultAsync();

    private async Task<Guid?> GetUniqueTenantOAuthAppIdAsync(VaultCredentialTypesEnum type)
    {
        var appIds = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(item =>
                item.TenantId == _currentTenantService.CurrentTenantId &&
                item.Scope == VaultCredentialScopeEnum.Tenant &&
                item.Type == type &&
                !item.IsDisabled)
            .IgnoreQueryFilters()
            .Select(item => item.Id)
            .Take(2)
            .ToListAsync();
        return appIds.Count == 1 ? appIds[0] : null;
    }

    private static Dictionary<Guid, ConnectorTarget> BuildTargetByEntryId(
        IEnumerable<User_Tool> entries,
        IReadOnlyCollection<ConnectorTarget> platformTargets,
        IReadOnlyCollection<ConnectorTarget> customTargets)
    {
        var platformById = platformTargets.ToDictionary(target => target.Id);
        var customById = customTargets.ToDictionary(target => target.Id);
        var targets = new Dictionary<Guid, ConnectorTarget>();
        foreach (var entry in entries)
        {
            if (entry.PlatformToolId is { } platformToolId &&
                platformById.TryGetValue(platformToolId, out var platformTarget))
            {
                targets[entry.Id] = platformTarget;
            }
            else if (entry.ToolId is { } toolId &&
                     customById.TryGetValue(toolId, out var customTarget))
            {
                targets[entry.Id] = customTarget;
            }
        }

        return targets;
    }

    private static bool IsConnectorAccessDependencyFailure(Exception exception) =>
        exception is HttpRequestException or InvalidDataException or TaskCanceledException or System.Text.Json.JsonException ||
        (exception is InvalidOperationException &&
         exception.Message.Contains("space membership", StringComparison.OrdinalIgnoreCase));

    private async Task<bool> IsUsablePersonalCredentialAsync(Guid credentialId, VaultCredentialTypesEnum credentialType)
    {
        var userId = _currentTenantService.CurrentUserId;
        return await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(item =>
                item.Id == credentialId &&
                item.TenantId == _currentTenantService.CurrentTenantId &&
                item.Scope == VaultCredentialScopeEnum.User &&
                item.CreatedByUserId == userId &&
                item.Type == credentialType &&
                !item.IsDisabled)
            .IgnoreQueryFilters()
            .AnyAsync();
    }

    private async Task<Dictionary<Guid, VaultCredentialTypesEnum>> LoadUsableTenantCredentialTypesAsync(
        IReadOnlyCollection<Guid> credentialIds)
    {
        if (credentialIds.Count == 0)
        {
            return [];
        }

        var ids = credentialIds.Distinct().ToList();
        var credentials = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(item =>
                ids.Contains(item.Id) &&
                item.TenantId == _currentTenantService.CurrentTenantId &&
                item.Scope == VaultCredentialScopeEnum.Tenant &&
                !item.IsDisabled)
            .IgnoreQueryFilters()
            .Select(item => new { item.Id, item.Type })
            .ToListAsync();
        return credentials.ToDictionary(item => item.Id, item => item.Type);
    }

    private static bool IsUsableSourceTenantApp(
        Guid? sourceTenantCredentialId,
        ConnectorTarget? target,
        IReadOnlyDictionary<Guid, VaultCredentialTypesEnum> tenantCredentialTypesById) =>
        sourceTenantCredentialId is { } sourceAppId &&
        target is not null &&
        !string.IsNullOrWhiteSpace(target.CredentialType) &&
        tenantCredentialTypesById.TryGetValue(sourceAppId, out var sourceType) &&
        string.Equals(sourceType.ToString(), target.CredentialType, StringComparison.OrdinalIgnoreCase);

    private async Task<bool> IsUsableSourceTenantAppAsync(Guid? sourceTenantCredentialId, ConnectorTarget? target)
    {
        if (sourceTenantCredentialId is not { } sourceAppId ||
            target is null ||
            string.IsNullOrWhiteSpace(target.CredentialType))
        {
            return false;
        }

        var tenantCredentialTypes = await LoadUsableTenantCredentialTypesAsync([sourceAppId]);
        return IsUsableSourceTenantApp(sourceAppId, target, tenantCredentialTypes);
    }

    private static List<Guid> GetPendingCleanupIds(ConnectorConnectAttempt? attempt)
    {
        if (attempt is null)
        {
            return [];
        }

        var cleanupIds = new List<Guid>();
        if (attempt.PendingCleanupCredentialIds is { Count: > 0 })
        {
            cleanupIds.AddRange(attempt.PendingCleanupCredentialIds);
        }

        if (string.Equals(attempt.Status, CleanupPending, StringComparison.OrdinalIgnoreCase) &&
            attempt.PendingCredentialId is { } legacyCredentialId)
        {
            cleanupIds.Add(legacyCredentialId);
        }

        return cleanupIds
            .Where(id => id != Guid.Empty)
            .Distinct()
            .ToList();
    }

    private static ServiceResponse<ConnectorConnectionDto> UpdateCleanupPending(
        ServiceResponse<ConnectorConnectionDto> serviceResponse,
        Guid userToolId,
        string message) =>
        serviceResponse.Update(
            message,
            200,
            new ConnectorConnectionDto
            {
                UserToolId = userToolId,
                State = "ReconnectNeeded",
                ErrorCode = CleanupPending,
            });

    private async Task<ConnectorConnectAttempt?> RecordCleanupPendingAsync(
        User_Tool entry,
        ConnectorConnectAttempt? attempt,
        IReadOnlyCollection<Guid> failedCredentialIds)
    {
        var failedIds = failedCredentialIds
            .Where(id => id != Guid.Empty)
            .Distinct()
            .ToList();
        if (failedIds.Count == 0)
        {
            return attempt;
        }

        var now = DateTimeOffset.UtcNow;
        var cleanupIds = GetPendingCleanupIds(attempt)
            .Concat(failedIds)
            .Distinct()
            .ToList();
        var isNewAttempt = attempt is null;
        if (attempt is null)
        {
            attempt = new ConnectorConnectAttempt
            {
                Id = Guid.NewGuid(),
                UserId = _currentTenantService.CurrentUserId,
                UserToolId = entry.Id,
                WindowStartedOn = now,
            };
        }

        attempt.Status = CleanupPending;
        attempt.PendingCleanupCredentialIds = cleanupIds;
        attempt.PendingCredentialId = null;
        attempt.FailureCode = CleanupPending;
        attempt.ConnectUrl = null;
        attempt.ExpiresAt = null;
        attempt.UpdatedOn = now;
        if (isNewAttempt)
        {
            await _unitOfWork.ConnectorConnectAttemptRepo.InsertAsync(attempt);
        }
        else
        {
            _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
        }

        entry.ConnectionErrorCode = CleanupPending;
        entry.ConnectionErrorOn = now;
        await UpdateEntryAfterCredentialCleanupAsync(entry);
        if (!await _unitOfWork.SaveAsync())
        {
            _logger.LogWarning("Failed to persist pending cleanup for connector {UserToolId}.", entry.Id);
        }

        return attempt;
    }

    private async Task UpdateEntryAfterCredentialCleanupAsync(User_Tool entry)
    {
        // IMPORTANT NOTE: deleting a referenced credential triggers the database
        // FK's ON DELETE SET NULL, advancing Postgres xmin used as the concurrency
        // token; detach and reload the version so the caller's pending update applies.
        _unitOfWork.User_ToolRepo.Detach(entry);
        entry.Version = await _unitOfWork.User_ToolRepo
            .GetByConditionAsync(item => item.Id == entry.Id)
            .Select(item => item.Version)
            .FirstOrDefaultAsync();
        _unitOfWork.User_ToolRepo.Update(entry);
    }

    private async Task<Dictionary<Guid, VaultCredential>> LoadUsableCredentialsAsync(
        IReadOnlyCollection<User_Tool> entries,
        IReadOnlyDictionary<Guid, ConnectorTarget> targetByEntryId)
    {
        var credentialTypeByCredentialId = new Dictionary<Guid, string?>();
        var userId = _currentTenantService.CurrentUserId;
        foreach (var entry in entries)
        {
            if (entry.CredentialId is not { } credentialId)
            {
                continue;
            }

            targetByEntryId.TryGetValue(entry.Id, out var target);
            credentialTypeByCredentialId[credentialId] = target?.CredentialType;
        }

        if (credentialTypeByCredentialId.Count == 0)
        {
            return [];
        }

        var credentialIds = credentialTypeByCredentialId.Keys.ToList();
        var credentials = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                credentialIds.Contains(w.Id) &&
                w.TenantId == _currentTenantService.CurrentTenantId &&
                w.Scope == VaultCredentialScopeEnum.User &&
                w.CreatedByUserId == userId &&
                !w.IsDisabled)
            .IgnoreQueryFilters()
            .ToListAsync();
        return credentials
            .Where(credential => IsUsableCredential(
                credential,
                credentialTypeByCredentialId.GetValueOrDefault(credential.Id)))
            .ToDictionary(credential => credential.Id);
    }

    private async Task<ConnectorTarget?> LoadTargetAsync(User_Tool entry)
    {
        if (entry.PlatformToolId is { } platformToolId)
        {
            return await LoadUsablePlatformTargetAsync(platformToolId);
        }

        return entry.ToolId is { } toolId
            ? await LoadUsableCustomTargetAsync(toolId)
            : null;
    }

    private async Task<ConnectorTarget?> LoadUsablePlatformTargetAsync(Guid platformToolId)
    {
        var platformTool = await _unitOfWork.PlatformToolRepo
            .GetByConditionAsync(w => w.Id == platformToolId && !w.IsDisabled && w.IsActive)
            .FirstOrDefaultAsync();
        if (platformTool is null || !await _platformToolTenantService.IsEnabledAsync(platformToolId))
        {
            return null;
        }

        return PlatformTarget(platformTool);
    }

    private async Task<ConnectorTarget?> LoadUsableCustomTargetAsync(Guid toolId)
    {
        var customTool = await _unitOfWork.ToolRepo
            .GetByConditionAsync(BuildCustomToolsPredicate(await GetAccessibleCustomToolIdsAsync()))
            .IgnoreQueryFilters()
            .FirstOrDefaultAsync(w => w.Id == toolId);

        return customTool is null ? null : CustomTarget(customTool);
    }

    private ConnectorTarget PlatformTarget(PlatformTool platformTool)
    {
        var credentialType = ResolvePlatformCredentialType(platformTool.ParsedSchema);
        return new ConnectorTarget(
            platformTool.Id,
            ComponentTypeEnum.Platform,
            platformTool.Name,
            platformTool.Description,
            credentialType,
            null,
            ToolOperationHelpers.ExtractOperations(platformTool.ParsedSchema, true),
            false,
            null);
    }

    private static ConnectorTarget CustomTarget(Tool customTool) =>
        new(
            customTool.Id,
            ComponentTypeEnum.Custom,
            customTool.Name,
            customTool.Description,
            customTool.AuthenticationType == ToolAuthenticationTypeEnum.None
                ? null
                : nameof(VaultCredentialTypesEnum.CustomApiTool),
            customTool.IconUrl,
            ToolOperationHelpers.ExtractOperations(customTool.ParsedSchema, customTool.IsVerified),
            true,
            customTool.AuthenticationType);

    private ConnectorToolDto BuildConnector(
        ConnectorTarget target,
        User_Tool? entry,
        IReadOnlyDictionary<Guid, VaultCredential> credentials,
        Dictionary<string, string> iconLookup,
        IReadOnlySet<VaultCredentialTypesEnum> configuredTenantOAuthTypes)
    {
        var isAdded = entry?.IsActive == true;
        VaultCredential? credential = null;
        if (isAdded && entry?.CredentialId is { } credentialId)
        {
            credentials.TryGetValue(credentialId, out credential);
        }

        VaultCredentialTypesEnum? credentialType = null;
        if (!string.IsNullOrWhiteSpace(target.CredentialType) &&
            Enum.TryParse<VaultCredentialTypesEnum>(target.CredentialType, true, out var parsedCredentialType))
        {
            credentialType = parsedCredentialType;
        }

        var supportsOAuth = credentialType is { } oauthType &&
                            PersonalConnectorPluginResolver.ResolveOAuthPlugin(oauthType, _corsairConfigRepository) is not null;
        var supportsApiKey = target.AuthenticationType is not null and not ToolAuthenticationTypeEnum.None ||
                             (credentialType is { } apiKeyType &&
                              PersonalConnectorPluginResolver.SupportsApiKey(apiKeyType, _corsairConfigRepository));
        var connectionState = "NotConnected";
        if (target.NoCredentialRequired)
        {
            connectionState = isAdded
                ? (string.IsNullOrWhiteSpace(entry?.ConnectionErrorCode) ? "Connected" : "ReconnectNeeded")
                : "NotConnected";
        }
        else if (!supportsOAuth && !supportsApiKey)
        {
            connectionState = "Unsupported";
        }
        else if (supportsOAuth &&
                 !supportsApiKey &&
                 (!credentialType.HasValue || !configuredTenantOAuthTypes.Contains(credentialType.Value)))
        {
            connectionState = "OAuthAppNeeded";
        }
        else if (isAdded)
        {
            if (!string.IsNullOrWhiteSpace(entry?.ConnectionErrorCode))
            {
                connectionState = "ReconnectNeeded";
            }
            else if (string.Equals(entry?.AuthMethod, "oauth_2", StringComparison.OrdinalIgnoreCase) &&
                     entry.SourceTenantCredentialId is null)
            {
                connectionState = "OAuthAppNeeded";
            }
            else if (credential is not null &&
                     credential.Scope == VaultCredentialScopeEnum.User &&
                     !string.IsNullOrWhiteSpace(entry?.AuthMethod))
            {
                connectionState = "Connected";
            }
            else
            {
                connectionState = "ReconnectNeeded";
            }
        }

        return new ConnectorToolDto
        {
            UserToolId = entry?.Id,
            ToolId = target.Id,
            Type = target.Type,
            Name = target.Name,
            Description = target.Description,
            Icon = ToolIconHelpers.ResolveIcon(target.Name, iconLookup),
            IconUrl = target.IconUrl,
            AuthenticationType = target.AuthenticationType,
            CredentialType = target.CredentialType,
            SupportsApiKey = supportsApiKey,
            SupportsOAuth = supportsOAuth,
            TenantOAuthAppConfigured = supportsOAuth &&
                                       credentialType is { } configuredType &&
                                       configuredTenantOAuthTypes.Contains(configuredType),
            IsAdded = isAdded,
            CredentialId = isAdded ? credential?.Id : null,
            CredentialName = isAdded ? credential?.Name : null,
            IsPersonalCredential = isAdded && credential?.Scope == VaultCredentialScopeEnum.User,
            AuthMethod = isAdded ? entry?.AuthMethod : null,
            CredentialFields = supportsApiKey && credentialType is { } fieldType
                ? PersonalConnectorCredentialSchema.GetFields(target.IsCustom, target.AuthenticationType, fieldType)
                : [],
            ConnectionState = connectionState,
            ConnectionErrorCode = entry?.ConnectionErrorCode,
            Actions = entry?.Actions is null
                ? DefaultActions(target.Operations, target.IsCustom)
                : NormalizeActions(ReadActions(entry.Actions), target.Operations, target.IsCustom),
        };
    }

    private async Task<List<ConnectorTarget>> LoadUsablePlatformTargetsAsync(
        IReadOnlyCollection<Guid>? requestedIds = null)
    {
        var enabledToolIds = await _platformToolTenantService.GetEnabledToolIdsAsync();
        if (enabledToolIds.Count == 0)
        {
            return [];
        }

        var toolIds = enabledToolIds.ToList();
        if (requestedIds is not null)
        {
            var requested = requestedIds.ToHashSet();
            toolIds = toolIds.Where(requested.Contains).ToList();
            if (toolIds.Count == 0)
            {
                return [];
            }
        }

        var platformTools = await _unitOfWork.PlatformToolRepo
            .GetByConditionAsync(w => toolIds.Contains(w.Id) && !w.IsDisabled && w.IsActive)
            .OrderBy(o => o.Name)
            .ToListAsync();
        return platformTools.Select(PlatformTarget).ToList();
    }

    private async Task<List<ConnectorTarget>> LoadUsableCustomTargetsAsync(
        IReadOnlyCollection<Guid>? requestedIds = null)
    {
        if (requestedIds is { Count: 0 })
        {
            return [];
        }

        var query = _unitOfWork.ToolRepo
            .GetByConditionAsync(BuildCustomToolsPredicate(await GetAccessibleCustomToolIdsAsync()))
            .IgnoreQueryFilters();
        if (requestedIds is not null)
        {
            var toolIds = requestedIds.ToList();
            query = query.Where(w => toolIds.Contains(w.Id));
        }

        var customTools = await query.OrderBy(o => o.Name).ToListAsync();
        return customTools.Select(CustomTarget).ToList();
    }

    private Expression<Func<Tool, bool>> BuildCustomToolsPredicate(Dictionary<Guid, ResourceAccessTypeEnum> accessibleToolIds)
    {
        var spaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        return ConnectorAccessHelpers.BuildUsableCustomToolsPredicate(
            _currentTenantService.CurrentTenantId,
            _currentTenantService.CurrentUserId,
            _currentTenantService.CurrentEnvType,
            spaceId,
            accessibleToolIds);
    }

    private Dictionary<Guid, ResourceAccessTypeEnum>? _accessibleCustomToolIds;

    private async Task<Dictionary<Guid, ResourceAccessTypeEnum>> GetAccessibleCustomToolIdsAsync()
    {
        if (_accessibleCustomToolIds is not null)
        {
            return _accessibleCustomToolIds;
        }

        var spaceId = _currentTenantService.CurrentSpaceId;
        if (spaceId != Guid.Empty &&
            !await _resourceUserAccessService.IsCurrentUserMemberOfSpaceAsync(spaceId))
        {
            _accessibleCustomToolIds = [];
            return _accessibleCustomToolIds;
        }

        var ids = await _resourceUserAccessService.GetAccessibleResourceIdsAsync(
            _currentTenantService.CurrentUserId,
            ResourceTypeEnum.Tool,
            ResourceAccessTypeEnum.Owner,
            ResourceAccessTypeEnum.View,
            ResourceAccessTypeEnum.Edit);

        _accessibleCustomToolIds = ids.ToDictionary(id => id, _ => ResourceAccessTypeEnum.View);
        return _accessibleCustomToolIds;
    }

    private bool IsUsableCredential(
        VaultCredential credential,
        string? credentialType)
    {
        if (credential.IsDisabled ||
            credential.TenantId != _currentTenantService.CurrentTenantId ||
            string.IsNullOrWhiteSpace(credentialType) ||
            !string.Equals(credential.Type.ToString(), credentialType, StringComparison.OrdinalIgnoreCase))
        {
            return false;
        }

        return credential.Scope == VaultCredentialScopeEnum.User &&
               credential.CreatedByUserId == _currentTenantService.CurrentUserId;
    }

    private string? ResolvePlatformCredentialType(JsonDocument? parsedSchema)
    {
        var pluginId = ToolOperationHelpers.TryGetCorsairPluginId(parsedSchema);
        return string.IsNullOrWhiteSpace(pluginId)
            ? null
            : _corsairConfigRepository.GetVaultCredentialTypeForPluginId(pluginId);
    }

    private async Task<HashSet<VaultCredentialTypesEnum>> LoadConfiguredTenantOAuthTypesAsync()
    {
        var types = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                w.TenantId == _currentTenantService.CurrentTenantId &&
                w.Scope == VaultCredentialScopeEnum.Tenant &&
                !w.IsDisabled)
            .IgnoreQueryFilters()
            .Select(w => w.Type)
            .Distinct()
            .ToListAsync();
        return types.ToHashSet();
    }

    private Dictionary<string, string> BuildIconLookup()
    {
        var iconLookup = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        ToolIconHelpers.AddCorsairIcons(iconLookup, _corsairIntegrationCatalogRepository.GetIconMap());
        return iconLookup;
    }

    private static bool IsReadOnlyMethod(string? method) =>
        string.Equals(method, "GET", StringComparison.OrdinalIgnoreCase) ||
        string.Equals(method, "HEAD", StringComparison.OrdinalIgnoreCase);

    private static List<ConnectorActionDto> DefaultActions(
        IEnumerable<UsableToolOperationDto> operations,
        bool isCustom) =>
        operations
            .Where(operation => !isCustom || operation.IsVerified)
            .Select(operation =>
            {
                var isReadOnly = !isCustom && IsReadOnlyMethod(operation.Method);
                return new ConnectorActionDto
                {
                    Action = operation.OperationId,
                    Approval = AutoApproval,
                    Method = operation.Method,
                    Summary = operation.Summary,
                    IsReadOnly = isReadOnly,
                };
            })
            .ToList();

    private static List<ConnectorActionDto> NormalizeActions(
        IEnumerable<ConnectorActionDto> requested,
        IEnumerable<UsableToolOperationDto> operations,
        bool isCustom)
    {
        var operationMap = operations
            .Where(operation => !isCustom || operation.IsVerified)
            .GroupBy(operation => operation.OperationId, StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.First(), StringComparer.Ordinal);

        var actions = new List<ConnectorActionDto>();
        foreach (var requestedAction in requested)
        {
            if (!operationMap.TryGetValue(requestedAction.Action, out var operation))
            {
                continue;
            }

            // IMPORTANT NOTE: a custom tool declares its own HTTP methods, so a
            // "GET" is not proof of a read; IsReadOnly stays false for custom
            // and never overrides the user's explicit approval choice.
            var isReadOnly = !isCustom && IsReadOnlyMethod(operation.Method);
            actions.Add(new ConnectorActionDto
            {
                Action = operation.OperationId,
                Approval = requestedAction.Approval == BlockedApproval ? BlockedApproval
                    : requestedAction.Approval == AutoApproval ? AutoApproval
                    : HumanApproval,
                Method = operation.Method,
                Summary = operation.Summary,
                IsReadOnly = isReadOnly,
            });
        }

        return actions;
    }

    private static List<ConnectorActionDto> ReadActions(JsonDocument? document)
    {
        if (document is null)
        {
            return [];
        }

        try
        {
            return document.RootElement.Deserialize<List<ConnectorActionDto>>(ActionJsonOptions) ?? [];
        }
        catch (System.Text.Json.JsonException)
        {
            return [];
        }
    }

    private static JsonDocument ToJsonDocument(List<ConnectorActionDto> actions) =>
        System.Text.Json.JsonSerializer.SerializeToDocument(actions, ActionJsonOptions);

    private async Task DeleteNewEntryAsync(User_Tool entry, ConnectorConnectAttempt attempt)
    {
        _unitOfWork.ConnectorConnectAttemptRepo.Delete(attempt);
        _unitOfWork.User_ToolRepo.Delete(entry);
        if (!await _unitOfWork.SaveAsync())
        {
            _logger.LogWarning("Failed to roll back unconnected new connector {UserToolId}.", entry.Id);
        }
    }

    private async Task<List<Guid>> DeleteStaleCredentialsAsync(Guid userToolId, params Guid?[] credentialIds)
    {
        var failedCredentialIds = new List<Guid>();
        foreach (var credentialId in credentialIds
            .Where(id => id is { } value && value != Guid.Empty)
            .Select(id => id!.Value)
            .Distinct())
        {
            if (!await DeleteReplacedCredentialAsync(credentialId, userToolId))
            {
                failedCredentialIds.Add(credentialId);
            }
        }

        return failedCredentialIds;
    }

    private async Task<bool> DeleteReplacedCredentialAsync(Guid credentialId, Guid userToolId)
    {
        var deleted = await _vaultCredentialService.DeletePersonalVaultCredentialAsync(
            credentialId,
            clearConnectorReferences: false);
        if (deleted.StatusCode is (< 200 or >= 300) and not 404)
        {
            _logger.LogWarning(
                "Failed to delete replaced personal credential {CredentialId} for connector {UserToolId}.",
                credentialId,
                userToolId);
            return false;
        }

        return true;
    }

    private async Task<bool> TryCompletePendingCleanupAsync(User_Tool entry, ConnectorConnectAttempt attempt)
    {
        var cleanupIds = GetPendingCleanupIds(attempt);
        if (!string.Equals(attempt.Status, CleanupPending, StringComparison.OrdinalIgnoreCase) &&
            cleanupIds.Count == 0)
        {
            return true;
        }

        var remainingCleanupIds = new List<Guid>();
        var entryChanged = false;
        foreach (var cleanupCredentialId in cleanupIds)
        {
            if (!await DeleteReplacedCredentialAsync(cleanupCredentialId, entry.Id))
            {
                remainingCleanupIds.Add(cleanupCredentialId);
                continue;
            }

            if (entry.CredentialId == cleanupCredentialId)
            {
                entry.CredentialId = null;
                entry.AuthMethod = null;
                entry.SourceTenantCredentialId = null;
                entryChanged = true;
            }
        }

        var now = DateTimeOffset.UtcNow;
        attempt.PendingCleanupCredentialIds = remainingCleanupIds;
        attempt.PendingCredentialId = null;
        attempt.Status = remainingCleanupIds.Count > 0 ? CleanupPending : "consumed";
        attempt.FailureCode = remainingCleanupIds.Count > 0 ? CleanupPending : null;
        attempt.ConnectUrl = null;
        attempt.ExpiresAt = null;
        attempt.UpdatedOn = now;
        _unitOfWork.ConnectorConnectAttemptRepo.Update(attempt);
        if (remainingCleanupIds.Count > 0)
        {
            entry.ConnectionErrorCode = CleanupPending;
            entry.ConnectionErrorOn = now;
            entryChanged = true;
        }
        else if (string.Equals(entry.ConnectionErrorCode, CleanupPending, StringComparison.OrdinalIgnoreCase))
        {
            entry.ConnectionErrorCode = null;
            entry.ConnectionErrorOn = null;
            entryChanged = true;
        }

        if (entryChanged)
        {
            await UpdateEntryAfterCredentialCleanupAsync(entry);
        }
        if (!await _unitOfWork.SaveAsync())
        {
            _logger.LogWarning("Failed to persist connector cleanup result for {UserToolId}.", entry.Id);
        }

        return remainingCleanupIds.Count == 0;
    }

    private static string ResolveOAuthConnectFailureCode(string? message, int statusCode)
    {
        if (statusCode == 400 &&
            (string.Equals(message, "oauth_app_missing", StringComparison.OrdinalIgnoreCase) ||
             (message?.Contains("Ask your admin", StringComparison.OrdinalIgnoreCase) ?? false)))
        {
            return "oauth_app_missing";
        }

        return statusCode == 404 ? "credential_missing" : "sidecar_unavailable";
    }

    private sealed record ConnectorTarget(
        Guid Id,
        ComponentTypeEnum Type,
        string Name,
        string? Description,
        string? CredentialType,
        string? IconUrl,
        List<UsableToolOperationDto> Operations,
        bool IsCustom,
        ToolAuthenticationTypeEnum? AuthenticationType)
    {
        public bool NoCredentialRequired => IsCustom && AuthenticationType == ToolAuthenticationTypeEnum.None;
    }
}
