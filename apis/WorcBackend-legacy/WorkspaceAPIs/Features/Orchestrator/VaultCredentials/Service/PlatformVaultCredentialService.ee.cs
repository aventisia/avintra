using System.Net.Http.Headers;

namespace WorkspaceAPIs.Services;

public class PlatformVaultCredentialService : IPlatformVaultCredentialService
{
    private const string AccountsRoute = "sa/platform-vault-credential";
    private static readonly Dictionary<string, string> ProviderKeyAliases = new()
    {
        ["gemini"] = "googlegemini",
        ["google"] = "googlegemini",
        ["googleai"] = "googlegemini",
        ["vertex"] = "vertexai",
        ["amazonnova"] = "bedrock",
    };

    private readonly TenantDbContext _tenantDbContext;
    private readonly IVaultCredentialService _vaultCredentialService;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ILogger<PlatformVaultCredentialService> _logger;
    private readonly string? _authHeader;

    public PlatformVaultCredentialService(
        TenantDbContext tenantDbContext,
        IVaultCredentialService vaultCredentialService,
        EnvironmentConfig environmentConfig,
        ILogger<PlatformVaultCredentialService> logger,
        IHttpContextAccessor httpContextAccessor)
    {
        _tenantDbContext = tenantDbContext;
        _vaultCredentialService = vaultCredentialService;
        _environmentConfig = environmentConfig;
        _logger = logger;
        _authHeader = httpContextAccessor.HttpContext?.Request?.Headers["Authorization"].FirstOrDefault();
    }

    public async Task<ServiceResponse<IEnumerable<VaultCredentialDto>>> GetPlatformVaultCredentialsAsync()
    {
        var serviceResponse = ServiceResponse<IEnumerable<VaultCredentialDto>>.Create("Failed to fetch platform credentials", 500);

        try
        {
            var credentials = await _tenantDbContext.ReadOnlyPlatformVaultCredentials
                .AsNoTracking()
                .OrderByDescending(w => w.CreatedOn)
                .ToListAsync();

            var dtos = credentials
                .Select(ToDto)
                .OfType<VaultCredentialDto>()
                .ToList();

            return serviceResponse.Update("Platform credentials fetched", 200, dtos);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while fetching platform credentials.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<TrueFalseResultDto>> IsPlatformVaultCredentialNameAvailableAsync(CheckAvailabilityDto checkAvailabilityDto)
    {
        var serviceResponse = ServiceResponse<TrueFalseResultDto>.Create("Failed to check credential name availability", 500);

        try
        {
            var name = checkAvailabilityDto.UserInput?.Trim();
            if (string.IsNullOrWhiteSpace(name))
            {
                return serviceResponse.Update("Credential name cannot be empty", 200, new TrueFalseResultDto { Result = false });
            }

            var isTaken = await _tenantDbContext.ReadOnlyPlatformVaultCredentials
                .AnyAsync(w => w.Name.ToLower() == name.ToLower());

            return isTaken
                ? serviceResponse.Update($"A credential named '{name}' already exists", 200, new TrueFalseResultDto { Result = false })
                : serviceResponse.Update($"Credential name '{name}' is available", 200, new TrueFalseResultDto { Result = true });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while checking platform credential name availability.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<VaultCredentialDto>> InsertPlatformVaultCredentialAsync(VaultCredentialDto vaultCredentialDto)
    {
        var serviceResponse = ServiceResponse<VaultCredentialDto>.Create("Failed to create platform credential", 500);

        try
        {
            vaultCredentialDto = TrimDtoStringPropsUtil.TrimDtoStringProps(vaultCredentialDto);

            var validation = _vaultCredentialService.ValidatePlatformModelCredential(vaultCredentialDto.Type, vaultCredentialDto.Data);
            if (validation.Data == null)
            {
                return serviceResponse.Update(validation.Message, validation.StatusCode);
            }

            if (!HasSecretValue(vaultCredentialDto.Type, validation.Data.EncryptedValues))
            {
                return serviceResponse.Update("A platform credential needs its secret value.", 400);
            }

            var accountsResponse = await SendToAccountsAsync(HttpMethod.Post, AccountsRoute, new
            {
                vaultCredentialDto.Name,
                Type = vaultCredentialDto.Type.ToString(),
                vaultCredentialDto.Description,
                Data = validation.Data.SanitizedDataJson,
                EncryptedValues = validation.Data.EncryptedValues,
            });

            return accountsResponse.StatusCode == 200
                ? serviceResponse.Update("Platform credential created", 200, ToDto(accountsResponse.Data))
                : serviceResponse.Update(accountsResponse.Message, accountsResponse.StatusCode);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Unexpected error while creating a platform credential.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<VaultCredentialDto>> UpdatePlatformVaultCredentialAsync(VaultCredentialDto vaultCredentialDto)
    {
        var serviceResponse = ServiceResponse<VaultCredentialDto>.Create("Failed to update platform credential", 500);

        try
        {
            vaultCredentialDto = TrimDtoStringPropsUtil.TrimDtoStringProps(vaultCredentialDto);

            var existing = await _tenantDbContext.ReadOnlyPlatformVaultCredentials
                .AsNoTracking()
                .FirstOrDefaultAsync(w => w.Id == vaultCredentialDto.Id);
            if (existing == null)
            {
                return serviceResponse.Update("Credential not found", 404);
            }

            if (!existing.Type.Equals(vaultCredentialDto.Type.ToString(), StringComparison.OrdinalIgnoreCase))
            {
                return serviceResponse.Update($"The type of credential '{existing.Name}' cannot be changed.", 400);
            }

            var validation = _vaultCredentialService.ValidatePlatformModelCredential(vaultCredentialDto.Type, vaultCredentialDto.Data);
            if (validation.Data == null)
            {
                return serviceResponse.Update(validation.Message, validation.StatusCode);
            }

            var accountsResponse = await SendToAccountsAsync(HttpMethod.Put, AccountsRoute, new
            {
                existing.Id,
                existing.Name,
                existing.Type,
                vaultCredentialDto.Description,
                Data = validation.Data.SanitizedDataJson,
                EncryptedValues = validation.Data.EncryptedValues,
            });

            return accountsResponse.StatusCode == 200
                ? serviceResponse.Update("Platform credential updated", 200, ToDto(accountsResponse.Data))
                : serviceResponse.Update(accountsResponse.Message, accountsResponse.StatusCode);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Unexpected error while updating platform credential with ID: {VaultCredentialId}", vaultCredentialDto.Id);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<bool>> DeletePlatformVaultCredentialAsync(Guid vaultCredentialId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete platform credential", 500);

        try
        {
            var accountsResponse = await SendToAccountsAsync(HttpMethod.Delete, $"{AccountsRoute}/{vaultCredentialId}", null);

            return accountsResponse.StatusCode == 200
                ? serviceResponse.Update("Platform credential deleted", 200, true)
                : serviceResponse.Update(accountsResponse.Message, accountsResponse.StatusCode);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Unexpected error while deleting platform credential with ID: {VaultCredentialId}", vaultCredentialId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<VaultCredentialDto>> GetPlatformModelCredentialAsync(string provider)
    {
        var serviceResponse = ServiceResponse<VaultCredentialDto>.Create("Unable to load credential. Please try again later.", 500);

        try
        {
            if (string.IsNullOrWhiteSpace(provider))
            {
                return serviceResponse.Update("Provider is required.", 400);
            }

            var providerKey = NormalizeProviderKey(provider);
            var credential = await _tenantDbContext.ReadOnlyPlatformVaultCredentials
                .AsNoTracking()
                .FirstOrDefaultAsync(w => w.Type.ToLower().Replace("_", "").Replace("-", "") == providerKey);

            var dto = credential == null ? null : ToDto(credential);
            if (credential == null || dto == null)
            {
                return serviceResponse.Update("Credential not found.", 404);
            }

            var encryptedValues = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, string>>(credential.EncryptedValues) ?? new Dictionary<string, string>();
            dto.Data = _vaultCredentialService.DecryptCredentialData(dto.Data, encryptedValues);

            return serviceResponse.Update("Credential retrieved successfully.", 200, dto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Unexpected error while retrieving the platform credential for provider: {Provider}", provider);
        }

        return serviceResponse;
    }

    private static string NormalizeProviderKey(string provider)
    {
        var key = provider.Trim().ToLowerInvariant().Replace("_", string.Empty).Replace("-", string.Empty);
        return ProviderKeyAliases.GetValueOrDefault(key, key);
    }

    private static bool HasSecretValue(VaultCredentialTypesEnum type, Dictionary<string, string> encryptedValues)
    {
        return type == VaultCredentialTypesEnum.Ollama
            || encryptedValues.Count == 0
            || encryptedValues.Values.Any(value => !string.IsNullOrEmpty(value));
    }

    private async Task<ServiceResponse<PlatformCredentialPayload>> SendToAccountsAsync(HttpMethod method, string route, object? payload)
    {
        var serviceResponse = ServiceResponse<PlatformCredentialPayload>.Create("Failed to reach the accounts service.", 502);

        var accountsApiBaseUrl = _environmentConfig.AccountsApiBaseUrl;
        if (string.IsNullOrWhiteSpace(accountsApiBaseUrl))
        {
            return serviceResponse.Update("Accounts API base URL is not configured.", 500);
        }

        using var httpClient = new HttpClient { Timeout = TimeSpan.FromSeconds(30) };
        using var request = new HttpRequestMessage(method, $"{accountsApiBaseUrl.TrimEnd('/')}/{route}");
        if (payload != null)
        {
            request.Content = JsonContent.Create(payload);
        }

        if (!string.IsNullOrWhiteSpace(_authHeader))
        {
            request.Headers.Authorization = AuthenticationHeaderValue.Parse(_authHeader);
        }

        using var response = await httpClient.SendAsync(request);
        var body = await response.Content.ReadAsStringAsync();

        var accountsResponse = TryReadResponse(body);
        if (!response.IsSuccessStatusCode)
        {
            _logger.LogWarning("AccountsAPIs platform credential endpoint returned {StatusCode} for {Method} {Route}.", (int)response.StatusCode, method, route);
            return serviceResponse.Update(accountsResponse?.Message ?? "The accounts service rejected the request.", (int)response.StatusCode);
        }

        return serviceResponse.Update(accountsResponse?.Message ?? "Success", 200, accountsResponse?.Data);
    }

    private static ServiceResponse<PlatformCredentialPayload>? TryReadResponse(string body)
    {
        try
        {
            return System.Text.Json.JsonSerializer.Deserialize<ServiceResponse<PlatformCredentialPayload>>(body, new System.Text.Json.JsonSerializerOptions { PropertyNameCaseInsensitive = true });
        }
        catch (System.Text.Json.JsonException)
        {
            return null;
        }
    }

    private static VaultCredentialDto? ToDto(PlatformCredentialPayload? payload)
    {
        if (payload == null || !Enum.TryParse<VaultCredentialTypesEnum>(payload.Type, true, out var type))
        {
            return null;
        }

        return new VaultCredentialDto
        {
            Id = payload.Id,
            Name = payload.Name,
            Type = type,
            Description = payload.Description,
            Data = System.Text.Json.JsonSerializer.Deserialize<object>(payload.Data) ?? new object(),
            AccessLevel = ResourceAccessTypeEnum.Owner,
        };
    }

    private static VaultCredentialDto? ToDto(PlatformVaultCredentialReadOnly credential)
    {
        if (!Enum.TryParse<VaultCredentialTypesEnum>(credential.Type, true, out var type))
        {
            return null;
        }

        return new VaultCredentialDto
        {
            Id = credential.Id,
            Name = credential.Name,
            Type = type,
            Description = credential.Description,
            Data = System.Text.Json.JsonSerializer.Deserialize<object>(credential.Data) ?? new object(),
            AccessLevel = ResourceAccessTypeEnum.Owner,
            CreatedOn = credential.CreatedOn,
            LastModifiedOn = credential.LastModifiedOn,
        };
    }

    private sealed class PlatformCredentialPayload
    {
        public Guid Id { get; set; }
        public string Name { get; set; } = string.Empty;
        public string Type { get; set; } = string.Empty;
        public string? Description { get; set; }
        public string Data { get; set; } = "{}";
    }
}
