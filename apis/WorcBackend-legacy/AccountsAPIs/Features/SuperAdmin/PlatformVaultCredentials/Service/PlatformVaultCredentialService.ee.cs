namespace AccountsAPIs.Services;

public class PlatformVaultCredentialService : IPlatformVaultCredentialService
{
    private readonly IUnitOfWork _unitOfWork;
    private readonly ILogger<PlatformVaultCredentialService> _logger;
    private readonly Guid _userId;

    public PlatformVaultCredentialService(IUnitOfWork unitOfWork, ILogger<PlatformVaultCredentialService> logger, IHttpContextAccessor httpContextAccessor)
    {
        _unitOfWork = unitOfWork;
        _logger = logger;
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
    }

    public async Task<ServiceResponse<PlatformVaultCredentialDto>> InsertPlatformVaultCredentialAsync(PlatformVaultCredentialDto platformVaultCredentialDto)
    {
        var serviceResponse = ServiceResponse<PlatformVaultCredentialDto>.Create("Failed to add platform credential", 500);

        try
        {
            var name = platformVaultCredentialDto.Name.Trim();
            var type = platformVaultCredentialDto.Type.Trim();

            if (name.Length == 0 || type.Length == 0)
                return serviceResponse.Update("Name and type are required", 400);

            var conflict = await FindConflictMessageAsync(name, type, null);
            if (conflict != null)
                return serviceResponse.Update(conflict, 409);

            var platformVaultCredential = new PlatformVaultCredential
            {
                Name = name,
                Type = type,
                Description = platformVaultCredentialDto.Description,
                Data = platformVaultCredentialDto.Data,
                EncryptedValues = JsonSerializer.Serialize(NonEmptyValues(platformVaultCredentialDto.EncryptedValues)),
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
            };

            await _unitOfWork.PlatformVaultCredentialRepo.InsertAsync(platformVaultCredential);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse;

            return serviceResponse.Update("Platform credential added", 201, ToDto(platformVaultCredential));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while adding a platform credential.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<PlatformVaultCredentialDto>> UpdatePlatformVaultCredentialAsync(PlatformVaultCredentialDto platformVaultCredentialDto)
    {
        var serviceResponse = ServiceResponse<PlatformVaultCredentialDto>.Create("Failed to update platform credential", 500);

        try
        {
            var platformVaultCredential = await _unitOfWork.PlatformVaultCredentialRepo
                .GetByConditionAsync(w => w.Id == platformVaultCredentialDto.Id)
                .FirstOrDefaultAsync();

            if (platformVaultCredential == null)
                return serviceResponse.Update("Platform credential not found", 404);

            if (!platformVaultCredential.Type.Equals(platformVaultCredentialDto.Type.Trim(), StringComparison.OrdinalIgnoreCase))
                return serviceResponse.Update("The type of a platform credential cannot be changed", 400);

            platformVaultCredential.Description = platformVaultCredentialDto.Description;
            platformVaultCredential.Data = platformVaultCredentialDto.Data;
            platformVaultCredential.EncryptedValues = JsonSerializer.Serialize(
                MergeEncryptedValues(platformVaultCredential.EncryptedValues, platformVaultCredentialDto.EncryptedValues));
            platformVaultCredential.LastModifiedByUserId = _userId;
            platformVaultCredential.LastModifiedOn = DateTimeOffset.UtcNow;

            _unitOfWork.PlatformVaultCredentialRepo.Update(platformVaultCredential);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse;

            return serviceResponse.Update("Platform credential updated", 200, ToDto(platformVaultCredential));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while updating platform credential: {PlatformVaultCredentialId}", platformVaultCredentialDto.Id);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<bool>> DeletePlatformVaultCredentialAsync(Guid platformVaultCredentialId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete platform credential", 500);

        try
        {
            var platformVaultCredential = await _unitOfWork.PlatformVaultCredentialRepo
                .GetByConditionAsync(w => w.Id == platformVaultCredentialId)
                .FirstOrDefaultAsync();

            if (platformVaultCredential == null)
                return serviceResponse.Update("Platform credential not found", 404);

            _unitOfWork.PlatformVaultCredentialRepo.Delete(platformVaultCredential);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse;

            return serviceResponse.Update("Platform credential deleted", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while deleting platform credential: {PlatformVaultCredentialId}", platformVaultCredentialId);
        }

        return serviceResponse;
    }

    private async Task<string?> FindConflictMessageAsync(string name, string type, Guid? ignoreId)
    {
        var lowerName = name.ToLower();
        var lowerType = type.ToLower();

        var others = await _unitOfWork.PlatformVaultCredentialRepo
            .GetByConditionAsync(w => w.Id != ignoreId && (w.Name.ToLower() == lowerName || w.Type.ToLower() == lowerType))
            .Select(w => new { w.Name, w.Type })
            .ToListAsync();

        if (others.Any(w => w.Name.Equals(name, StringComparison.OrdinalIgnoreCase)))
            return $"A platform credential with the name '{name}' already exists";

        if (others.Any())
            return $"A platform credential for type '{type}' already exists";

        return null;
    }

    private static Dictionary<string, string> NonEmptyValues(Dictionary<string, string> values) =>
        values.Where(kv => !string.IsNullOrEmpty(kv.Value)).ToDictionary(kv => kv.Key, kv => kv.Value);

    // IMPORTANT NOTE: the field set of a type is fixed, so incoming values only override stored ones and a blank incoming secret keeps the stored secret.
    private static Dictionary<string, string> MergeEncryptedValues(string storedJson, Dictionary<string, string> incoming)
    {
        var merged = JsonSerializer.Deserialize<Dictionary<string, string>>(storedJson) ?? new Dictionary<string, string>();

        foreach (var kv in NonEmptyValues(incoming))
            merged[kv.Key] = kv.Value;

        return merged;
    }

    private static PlatformVaultCredentialDto ToDto(PlatformVaultCredential platformVaultCredential) => new()
    {
        Id = platformVaultCredential.Id,
        Name = platformVaultCredential.Name,
        Type = platformVaultCredential.Type,
        Description = platformVaultCredential.Description,
        Data = platformVaultCredential.Data,
    };
}
