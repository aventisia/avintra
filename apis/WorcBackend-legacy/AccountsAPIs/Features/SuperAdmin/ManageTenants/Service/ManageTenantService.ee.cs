namespace AccountsAPIs.Services;

public class ManageTenantService : IManageTenantService
{
    private readonly ILogger<ManageTenantService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly Guid _userTenantId;
    private readonly ITenantPermanentDeletionService _tenantPermanentDeletionService;

    public ManageTenantService(
        ILogger<ManageTenantService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService,
        ITenantPermanentDeletionService tenantPermanentDeletionService)
    {
        _userTenantId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("tntid") ?? Guid.Empty.ToString());

        _logger = logger;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _tenantPermanentDeletionService = tenantPermanentDeletionService;
    }

    // Deletes a tenant and all associated data after validation checks. Performs tenant validation (e.g., if it exists, is editable, not default, has no billing history), then attempts to delete the tenant record and all related data.
    public async Task<ServiceResponse<bool>> DeleteTenantAsync()
    {
        // Default failed serviceResponse object
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to delete tenant. Please try again later."
        };

        try
        {
            // Check if the user's (requester) tenant ID is the same as the tenant ID to delete If the user tries to delete their own tenant, we prevent it.
            if (_currentTenantService.CurrentTenantId == _userTenantId)
            {
                serviceResponse.Message = "You cannot delete your own tenant.";
                return serviceResponse;
            }

            // Fetch tenant ID from current tenant service (set via passing tenantId in the header), which should be used for deletion
            var tenantIdToBeDeleted = _currentTenantService.CurrentTenantId;

            // Fetch tenant from repository with deletion constraints
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(w =>
                    w.IsEditable &&
                    w.Id != _userTenantId && // Exclude the current tenant from being deleted
                    w.Id == tenantIdToBeDeleted)
                .AsNoTracking()
                .SingleOrDefaultAsync();

            // Check if tenant exists
            if (tenant == null)
            {
                serviceResponse.Message = "Tenant does not exist or is not eligible for deletion.";
                return serviceResponse;
            }

            if (tenant.ArchiveStatus == TenantArchiveStatusEnum.Deleted)
            {
                serviceResponse.StatusCode = 409;
                serviceResponse.Message = "Deleted tenant cannot be deleted";
                return serviceResponse;
            }

            // Check if tenant is a default system tenant (can't delete default tenant)
            if (tenant.IsDefault)
            {
                serviceResponse.StatusCode = 409;
                serviceResponse.Message = "Cannot delete the system default tenant.";
                return serviceResponse;
            }

            // Check for billing history (paid tenants can't be deleted)
            var hasBillingHistory = await _unitOfWork.BillingHistoryRepo
                .GetByConditionAsync(w => w.TenantId == tenant.Id)
                .AnyAsync();

            if (hasBillingHistory)
            {
                serviceResponse.StatusCode = 409;
                serviceResponse.Message = "Cannot delete a tenant with existing billing history.";
                return serviceResponse;
            }

            if (!await _tenantPermanentDeletionService.PurgeTenantDataAsync(tenant.Id))
            {
                return serviceResponse;
            }

            // Update response to indicate successful deletion
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200; // Success status code
            serviceResponse.Message = "Tenant deleted successfully.";
            return serviceResponse;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to delete tenant.");
        }
        return serviceResponse;
    }

    // Retrieves the support configuration for a tenant.
    public async Task<ServiceResponse<TenantSupportConfigDto>> GetTenantSupportConfigAsync(Guid tenantId)
    {
        var serviceResponse = new ServiceResponse<TenantSupportConfigDto>
        {
            Data = null,
            Message = "Failed to retrieve support configuration."
        };

        try
        {
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(w => w.Id == tenantId)
                .SingleOrDefaultAsync();

            if (tenant == null)
            {
                serviceResponse.Message = "Tenant not found";
                return serviceResponse;
            }

            serviceResponse.Data = new TenantSupportConfigDto
            {
                IsChangeRequestEnabled = tenant.IsChangeRequestEnabled
            };
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Support configuration retrieved successfully";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving support config for tenant {TenantId}", tenantId);
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Updates the support configuration for a tenant.
    public async Task<ServiceResponse<TenantSupportConfigDto>> UpdateTenantSupportConfigAsync(Guid tenantId, TenantSupportConfigDto configDto)
    {
        var serviceResponse = new ServiceResponse<TenantSupportConfigDto>
        {
            Data = null,
            Message = "Failed to update support configuration."
        };

        try
        {
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(w => w.Id == tenantId)
                .SingleOrDefaultAsync();

            if (tenant == null)
            {
                serviceResponse.Message = "Tenant not found";
                return serviceResponse;
            }

            tenant.IsChangeRequestEnabled = configDto.IsChangeRequestEnabled;
            tenant.LastModifiedOn = DateTimeOffset.UtcNow;
            _unitOfWork.TenantRepo.Update(tenant);

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            serviceResponse.Data = new TenantSupportConfigDto
            {
                IsChangeRequestEnabled = tenant.IsChangeRequestEnabled
            };
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Support configuration updated successfully";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error updating support config for tenant {TenantId}", tenantId);
            return serviceResponse;
        }

        return serviceResponse;
    }
}
