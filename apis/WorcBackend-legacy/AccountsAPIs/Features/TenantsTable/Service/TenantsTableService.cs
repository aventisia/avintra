namespace AccountsAPIs.Services;

public class TenantsTableService : ITenantsTableService
{
    private readonly ILogger<TenantsTableService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly UserManager<AccountUser> _userManager;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IAzureBlobStorageService _azureBlobStorageService;
    private readonly AccountsDbContext _accountsDbContext;
    private readonly IEmailService _emailService;
    private readonly ITenantPermanentDeletionService _tenantPermanentDeletionService;
    private readonly Guid _userId;
    private readonly string _userEmail;
    private readonly string _jwt;
    private readonly EnvironmentConfig _environmentConfig;


    public TenantsTableService(
        ILogger<TenantsTableService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService,
        IAzureBlobStorageService azureBlobStorageService,
        AccountsDbContext accountsDbContext,
        EnvironmentConfig environmentConfig,
        UserManager<AccountUser> userManager,
        IEmailService emailService,
        ITenantPermanentDeletionService tenantPermanentDeletionService)
    {
        // Set _userId
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        _userEmail = httpContextAccessor.HttpContext?.User?.FindFirstValue("email") ?? string.Empty;
        _jwt = GetJwtOfRequestUtil.GetJwtOfRequest(httpContextAccessor.HttpContext) ?? "jwt-not-found";

        _logger = logger;
        _unitOfWork = unitOfWork;
        _userManager = userManager;
        _currentTenantService = currentTenantService;
        _azureBlobStorageService = azureBlobStorageService;
        _accountsDbContext = accountsDbContext;
        _emailService = emailService;
        _tenantPermanentDeletionService = tenantPermanentDeletionService;
        _environmentConfig = environmentConfig;
    }

    // Retrieves all tenants.
    public async Task<ServiceResponse<IEnumerable<TenantsTableDto>>> GetTenantsAsync(TenantFilterQuery tenantFilterQuery)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = new ServiceResponse<IEnumerable<TenantsTableDto>>
        {
            Data = null,
            StatusCode = 400
        };

        try
        {
            // If either StartDate or EndDate is not provided, default the date range to the last 1 month (from today in UTC)
            if (!tenantFilterQuery.StartDate.HasValue || !tenantFilterQuery.EndDate.HasValue)
            {
                tenantFilterQuery.StartDate = DateTime.UtcNow.Date.AddMonths(-1);
                tenantFilterQuery.EndDate = DateTime.UtcNow.Date;
            }

            // IMPORTANT NOTE: Npgsql only writes UTC DateTimeOffset values; query dates bind with the server's local offset.
            tenantFilterQuery.StartDate = new DateTimeOffset(tenantFilterQuery.StartDate.Value.Date, TimeSpan.Zero);
            tenantFilterQuery.EndDate = new DateTimeOffset(tenantFilterQuery.EndDate.Value.Date, TimeSpan.Zero);

            // Fetch the list of tenants 
            var tenants = await _unitOfWork.TenantRepo
                .GetByConditionAsync(w => true)
                .OrderByDescending(o => o.CreatedOn)
                .ToListAsync();

            // Extract tenantIds and userIds for use in other queries
            var tenantIds = tenants.Select(s => s.Id).ToList();
            var userIds = tenants.SelectMany(s => new[] { s.CreatedByUserId, s.LastModifiedByUserId }).Distinct().ToList();

            // Fetch data for account users, tenant subscriptions, tenant credits, and container sizes in parallel
            var accountUsers = await _unitOfWork.AccountUserRepo
                .GetByConditionAsync(w => w.TenantId != null && tenantIds.Contains(w.TenantId.Value))
                .ToListAsync();

            // Extract the user ids belonging to the tenants so we can look up their session activity.
            var tenantUserIds = accountUsers.Select(s => s.Id).ToList();

            // Fetch the most recent session activity (active session refresh or session
            // termination) for the tenant's users. This is used to derive the tenant's
            // "last used" date.
            var activeSessionLastUsed = await _unitOfWork.ActiveSessionRepo
                .GetByConditionAsync(w => tenantUserIds.Contains(w.UserId))
                .GroupBy(g => g.UserId)
                .Select(s => new { UserId = s.Key, LastUsed = s.Max(x => x.LastRefreshOn) })
                .ToDictionaryAsync(td => td.UserId, td => td.LastUsed);

            var sessionLogLastUsed = await _unitOfWork.SessionLogRepo
                .GetByConditionAsync(w => tenantUserIds.Contains(w.UserId))
                .GroupBy(g => g.UserId)
                .Select(s => new { UserId = s.Key, LastUsed = s.Max(x => x.SessionTerminatedOn) })
                .ToDictionaryAsync(td => td.UserId, td => td.LastUsed);

            var tenantSubscriptions = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w => tenantIds.Contains(w.TenantId) && w.IsActive)
                .Include(i => i.Plan)
                .GroupBy(g => g.TenantId)
                .Select(s => s.FirstOrDefault())
                .ToDictionaryAsync(td => td.TenantId, td => td);

            var tenantCredits = await _unitOfWork.TenantCreditRepo
                .GetByConditionAsync(w => tenantIds.Contains(w.TenantId) && w.ExpiredOn.Date > DateTimeOffset.UtcNow.Date)
                .GroupBy(g => g.TenantId)
                .Select(s => new { TenantId = s.Key, TotalCredits = s.Sum(x => x.AvailableCredits) })
                .ToDictionaryAsync(td => td.TenantId, td => td.TotalCredits);

            var tenantCreditsUssages = await _unitOfWork.CreditUsageRepo
                .GetByConditionAsync(w => tenantIds.Contains(w.TenantId) && w.UsedAt.Date >= tenantFilterQuery.StartDate.Value && w.UsedAt.Date <= tenantFilterQuery.EndDate.Value)
                .GroupBy(g => g.TenantId)
                .Select(s => new { TenantId = s.Key, TotalCredits = s.Sum(x => x.CreditsUsed) })
                .ToDictionaryAsync(td => td.TenantId, td => td.TotalCredits);

            // This one is safe to run separately (not EF). Wrap it in its own try/catch so a
            // transient Azure Blob Storage failure (e.g. network issue) does not fail the whole
            // tenants list. When it fails, storage sizes simply default to 0.
            Dictionary<string, long> tenantContainerSizes;
            try
            {
                tenantContainerSizes = await _azureBlobStorageService
                    .GetAllContainersWithSizeAsync(tenants.Select(s => s.ContainerName).ToList());
            }
            catch (Exception ex)
            {
                _logger.LogWarning(ex, "Failed to retrieve container sizes for tenants; continuing with default sizes.");
                tenantContainerSizes = new Dictionary<string, long>();
            }

            // Create a dictionary for tenant managers' names (CreatedBy and LastModifiedBy)
            var tenantManagers = accountUsers
                .Where(w => userIds.Contains(w.Id))
                .ToDictionary(td => td.Id, td => td.FirstName + " " + td.LastName);

            // Build query string with dynamic date filters
            var url = $"{_environmentConfig.WorkspaceApiBaseUrl}/sa/tenant/summary" +
                $"?startDate={tenantFilterQuery.StartDate.Value.UtcDateTime:O}" +
                $"&endDate={tenantFilterQuery.EndDate.Value.UtcDateTime:O}";

            // Call external API with query parameters. Wrap in its own try/catch so a transient
            // failure (e.g. SSL/network issue to the Workspace API) does not fail the whole
            // tenants list. When it fails, the summary metrics simply default to 0.
            var tenantSummaries = new Dictionary<Guid, TenantTableSummaryDto>();
            try
            {
                HttpResponseMessage response = await RequestExternalAPIUtil.RequestExternalAPI(
                    CrudTypesEnum.Read,
                    url,
                    _jwt);

                // Proceed only if API call was successful (status code 2xx)
                if (response.IsSuccessStatusCode)
                {
                    // Read response content as JSON string
                    var content = await response.Content.ReadAsStringAsync();

                    // Deserialize JSON into ServiceResponse DTO (case-insensitive mapping)
                    var result = JsonSerializer.Deserialize<ServiceResponse<IEnumerable<TenantTableSummaryDto>>>(
                        content,
                        new JsonSerializerOptions { PropertyNameCaseInsensitive = true });

                    // Convert list into dictionary for faster lookup by TenantId
                    if (result?.Data != null)
                        tenantSummaries = result.Data.ToDictionary(td => td.TenantId, td => td);
                }
            }
            catch (Exception ex)
            {
                _logger.LogWarning(ex, "Failed to retrieve tenant job summary from Workspace API; continuing with default summary metrics.");
            }

            // Map the retrieved data into a list of TenantsTableDto objects
            var tenantsTableDtoList = tenants.Select(tenant =>
            {
                // Map tenant data to TenantsTableDto
                var tenantsTableDto = tenant.Adapt<TenantsTableDto>();

                // Retrieve related data for each tenant using TryGetValue to avoid missing data errors
                tenantManagers.TryGetValue(tenant.CreatedByUserId, out var createdBy);
                tenantManagers.TryGetValue(tenant.LastModifiedByUserId, out var modifiedBy);
                tenantSubscriptions.TryGetValue(tenant.Id, out var subscription);
                tenantCredits.TryGetValue(tenant.Id, out var credit);
                tenantContainerSizes.TryGetValue(tenant.ContainerName, out var containerSize);
                tenantCreditsUssages.TryGetValue(tenant.Id, out var creditsUsed);
                tenantSummaries.TryGetValue(tenant.Id, out var summary);

                // Assign values to the DTO properties
                tenantsTableDto.CreatedBy = createdBy;
                tenantsTableDto.LastModifiedBy = modifiedBy;
                tenantsTableDto.ActivePlan = subscription?.Plan?.Name;
                tenantsTableDto.RenewalDate = subscription?.NextBillingDate != null
                                            ? (DateTimeOffset)subscription.NextBillingDate
                                            : default;
                tenantsTableDto.AvailableCredits = (decimal)credit;
                tenantsTableDto.TotalUsers = accountUsers.Count(w => w.TenantId == tenantsTableDto.Id);
                tenantsTableDto.StorageSize = containerSize;
                tenantsTableDto.ConsumedCredits = creditsUsed;
                tenantsTableDto.TotalExecutionTime = summary?.ExecutionTime ?? 0;
                tenantsTableDto.PublishAgent = summary?.PublishAgent ?? 0;
                tenantsTableDto.TotalJobs = summary?.TotalJobs ?? 0;

                // Determine the tenant's last used date as the most recent session activity
                // (active session refresh or session termination) across all of its users.
                var tenantUserIds = accountUsers
                    .Where(w => w.TenantId == tenantsTableDto.Id)
                    .Select(w => w.Id)
                    .ToList();

                var lastUsedDates = new List<DateTimeOffset>();
                foreach (var userId in tenantUserIds)
                {
                    if (activeSessionLastUsed.TryGetValue(userId, out var activeLastUsed))
                        lastUsedDates.Add(activeLastUsed);
                    if (sessionLogLastUsed.TryGetValue(userId, out var logLastUsed))
                        lastUsedDates.Add(logLastUsed);
                }

                tenantsTableDto.LastLoginDate = lastUsedDates.Count > 0
                    ? lastUsedDates.Max()
                    : tenant.CreatedOn;

                return tenantsTableDto;
            }).ToList();

            // Task successful
            serviceResponse.Data = tenantsTableDtoList;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenants retrieved successfully";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to retrieve tenants.");
            return serviceResponse;
        }

        return serviceResponse;
    }


    // Retrieves all tenants.
    public async Task<ServiceResponse<TenantsTableDto>> GetTenantAsync(Guid? id)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = new ServiceResponse<TenantsTableDto>
        {
            Data = null,
            StatusCode = 400
        };

        try
        {
            // Try to get tenants
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(w =>
                    w.IsEditable && !w.IsDefault && w.Id == (id ?? _currentTenantService.CurrentTenantId))
                .SingleOrDefaultAsync();

            // Get tenant manager's full name list
            var managerIds = new[] { tenant.CreatedByUserId, tenant.LastModifiedByUserId }.Distinct().ToList();
            var tenantManagers = await _unitOfWork.AccountUserRepo
                .GetByConditionAsync(w => managerIds.Contains(w.Id))
                .Select(s => new { s.Id, UserFullName = s.FirstName + " " + s.LastName })
                .ToListAsync();

            // Default mapping
            var tenantsTableDto = tenant.Adapt<TenantsTableDto>();

            // Get CreatedBy user full name
            tenantsTableDto.CreatedBy = tenantManagers
                .FirstOrDefault(manager => manager.Id == tenant.CreatedByUserId)?.UserFullName;

            // Get LastModifiedBy user full name
            tenantsTableDto.LastModifiedBy = tenantManagers
                .FirstOrDefault(manager => manager.Id == tenant.LastModifiedByUserId)?.UserFullName;

            // Task successful
            serviceResponse.Data = tenantsTableDto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenants retrieved successfully";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to retrieve tenant {TenantId}.", id);
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Retrieves a list of tenant options.
    public async Task<ServiceResponse<IEnumerable<SelectOption>>> GetTenantOptionListAsync(TenantTypesEnum? tenantType)
    {
        // Initialize the service response with a default null data and an error message
        var serviceResponse = new ServiceResponse<IEnumerable<SelectOption>>
        {
            Data = null,
            Message = "Failed to retrieve tenants. Please try again."
        };

        try
        {
            // Retrieve all tenants from the repository
            var tenants = await _unitOfWork.TenantRepo.GetByConditionAsync(w => w.IsEditable && !w.IsDefault && w.ArchiveStatus == TenantArchiveStatusEnum.Active).ToListAsync();

            // If a specific tenant type is provided, filter the tenants accordingly
            if (tenantType.HasValue)
            {
                tenants = tenants.Where(a => a.Type == tenantType).ToList();
            }

            // Map the filtered tenant list to SelectOption and update the response
            serviceResponse.Data = tenants.Adapt<IEnumerable<SelectOption>>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenants retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to retrieve tenant options.");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Retrieves a list of tenant options.
    public async Task<ServiceResponse<IEnumerable<SelectOption>>> SearchTenantOptionListAsync(SearchSelectOptionDto searchOption)
    {
        // Initialize the service response with a default null data and an error message
        var serviceResponse = new ServiceResponse<IEnumerable<SelectOption>>
        {
            Data = null,
            Message = "Failed to retrieve tenants. Please try again."
        };

        try
        {
            // Retrieve all tenants from the repository
            var tenants = await _unitOfWork.TenantRepo.GetByConditionAsync(t =>
            t.IsEditable && !t.IsDefault && t.ArchiveStatus == TenantArchiveStatusEnum.Active && (string.IsNullOrWhiteSpace(searchOption.UserInput) || t.Name.ToLower().Contains(searchOption.UserInput.ToLower()))).ToListAsync();

            // Map the filtered tenant list to SelectOption and update the response
            serviceResponse.Data = tenants.Adapt<IEnumerable<SelectOption>>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenants retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to search tenant options.");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Checks the availability of a tenant name.
    public async Task<ServiceResponse<TrueFalseResultDto>> IsTenantNameAvailableAsync(CheckAvailabilityDto checkAvailabilityDto)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = new ServiceResponse<TrueFalseResultDto>
        {
            Data = null,
            Message = "Failed to check tenant name availability. Please try again"
        };

        try
        {
            // Validate tenant uniqueness
            var tenantAlreadyExists = await _unitOfWork.TenantRepo
                                        .GetByConditionAsync(w => w.Name.ToLower() == checkAvailabilityDto.UserInput.Trim().ToLower())
                                        .FirstOrDefaultAsync();

            // Tenant already exists
            if (tenantAlreadyExists != null)
            {
                serviceResponse.Data = new TrueFalseResultDto { Result = false };
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "A tenant with same name already exists. Please enter a unique name";
                return serviceResponse;
            }

            // Task successful
            serviceResponse.Data = new TrueFalseResultDto { Result = true };
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = $"{checkAvailabilityDto.UserInput.Trim()} tenant name is available";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to check tenant name availability.");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Inserts a new tenant.
    public async Task<ServiceResponse<TenantsTableDto>> InsertTenantAsync(TenantsTableDto tenantsTableDto)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = ServiceResponse<TenantsTableDto>.Create("Failed to insert tenant. Please try again", 500);

        try
        {
            // Validate tenant uniqueness
            var tenantAlreadyExists = await _unitOfWork.TenantRepo
                                        .GetByConditionAsync(w => w.Name.ToLower() == tenantsTableDto.Name.ToLower())
                                        .FirstOrDefaultAsync();

            // Tenant already exists
            if (tenantAlreadyExists != null)
            {
                return serviceResponse.Update("A tenant with same Name already exists. Please enter a unique name", 409);
            }

            // Trim dto' string props
            tenantsTableDto = TrimDtoStringPropsUtil.TrimDtoStringProps(tenantsTableDto);

            if (!SsoConfigHelpers.IsValidTenantDomain(tenantsTableDto.Domain))
            {
                return serviceResponse.Update("Enter a valid email domain (for example, company.com).", 400);
            }

            // Single sign-on is bound to a tenant only through the Tenant Admin consent flow
            if (tenantsTableDto.IsSSOEnabled == true)
            {
                return serviceResponse.Update("Connect the identity provider from the tenant admin settings before enabling single sign-on.", 400);
            }

            var provisioningInputError = NormalizeProvisioningUsers(tenantsTableDto);
            if (provisioningInputError != null)
            {
                return serviceResponse.Update(provisioningInputError, 400);
            }

            // Default mapping
            var newTenant = tenantsTableDto.Adapt<Tenant>();
            newTenant.ContainerName = TenantContainerUtil.GenerateName(newTenant.Name);
            newTenant.CreatedByUserId = _userId;
            newTenant.LastModifiedByUserId = _userId;
            newTenant.IsDefault = false; // DO NOT CHANGE THIS
            newTenant.IsEditable = true; // DO NOT CHANGE THIS
            newTenant.ArchiveStatus = TenantArchiveStatusEnum.Active;
            newTenant.ArchivedOn = null;

            // Additional mapping
            newTenant.ExpiresOn = tenantsTableDto.ExpiresOn ?? DateTimeOffset.MaxValue; // TODO: We need to remove or update it;
            newTenant.DaysBeforePwdExpires = tenantsTableDto.DaysBeforePwdExpires ?? 730;
            newTenant.IdleSessionTimeoutMinutes = tenantsTableDto.IdleSessionTimeoutMinutes ?? 10;
            newTenant.DbOption = tenantsTableDto.DbOption ?? DatabaseOptionsEnum.Shared;
            newTenant.DbCredentials = $"User ID={tenantsTableDto.DbUserId ?? ""};Password={tenantsTableDto.DbPwd ?? ""};";
            newTenant.DbHost = $"Host={tenantsTableDto.DbHost ?? ""};Port={tenantsTableDto.DbPort ?? 0};";

            // Insert tenant
            await _unitOfWork.TenantRepo.InsertAsync(newTenant);

            // Insert-Job failed
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            // Seed the tenant's default "Central" space so it exists immediately after creation
            // for every deployment type (community, commercial, enterprise).
            var centralSpaceId = await DefaultSpaceHelpers.EnsureDefaultSpaceAsync(
                _accountsDbContext, newTenant.Id, newTenant.CreatedByUserId, newTenant.LastModifiedByUserId, _logger);

            var billingContact = tenantsTableDto.ClientFirstUser ?? tenantsTableDto.SupportUser;
            var billingContactName = billingContact == null ? null : $"{billingContact.FirstName} {billingContact.LastName}".Trim();

            var subscriptionAttached = false;
            var billingDetailSeeded = false;
            try
            {
                (subscriptionAttached, billingDetailSeeded) = await AccountProvisioningHelpers.CreateDefaultTenantSubscriptionAsync(
                    _unitOfWork,
                    _accountsDbContext,
                    _environmentConfig,
                    _logger,
                    newTenant.Id,
                    _userId,
                    newTenant.Country,
                    billingContact?.Email,
                    string.IsNullOrWhiteSpace(billingContactName) ? null : billingContactName);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Failed to attach the default subscription to tenant {TenantId}.", newTenant.Id);
            }

            var userProvisioningFailures = await ProvisionTenantUsersAsync(newTenant.Id, centralSpaceId, tenantsTableDto);

            var creationIssues = new List<string>();
            if (!subscriptionAttached)
            {
                creationIssues.Add("the default subscription could not be attached");
            }
            else if (!billingDetailSeeded)
            {
                creationIssues.Add("the billing detail could not be created");
            }
            if (userProvisioningFailures.Count > 0)
            {
                creationIssues.Add($"users not added: {string.Join("; ", userProvisioningFailures)}");
            }

            // Task successful
            var responseMessage = creationIssues.Count == 0
                ? "Tenant created successfully"
                : $"Tenant created, but {string.Join("; ", creationIssues)}";
            if (creationIssues.Count > 0)
            {
                _logger.LogWarning("Tenant {TenantId} created with issues: {Issues}", newTenant.Id, responseMessage);
            }
            serviceResponse.Update(responseMessage, 200, newTenant.Adapt<TenantsTableDto>());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to insert tenant.");
            return serviceResponse;
        }

        return serviceResponse;
    }

    private static string? NormalizeProvisioningUsers(TenantsTableDto tenantsTableDto)
    {
        var supportUser = tenantsTableDto.SupportUser;
        var supportUserError = NormalizeProvisioningUser(ref supportUser, "Support user");
        if (supportUserError != null) return supportUserError;
        tenantsTableDto.SupportUser = supportUser;

        var clientFirstUser = tenantsTableDto.ClientFirstUser;
        var clientFirstUserError = NormalizeProvisioningUser(ref clientFirstUser, "Client first user");
        if (clientFirstUserError != null) return clientFirstUserError;
        tenantsTableDto.ClientFirstUser = clientFirstUser;

        return null;
    }

    private static string? NormalizeProvisioningUser(ref TenantProvisioningUserDto? user, string label)
    {
        if (user == null) return null;

        user.FirstName = user.FirstName?.Trim() ?? string.Empty;
        user.LastName = user.LastName?.Trim() ?? string.Empty;
        user.Email = user.Email?.Trim() ?? string.Empty;

        if (user.FirstName.Length == 0 && user.LastName.Length == 0 && user.Email.Length == 0)
        {
            user = null;
            return null;
        }

        if (user.FirstName.Length == 0) return $"{label} first name is required.";
        if (!ProvisioningNameRegex.IsMatch(user.FirstName)) return $"{label} first name can only contain letters and a single space between words.";
        if (user.LastName.Length == 0) return $"{label} last name is required.";
        if (!ProvisioningNameRegex.IsMatch(user.LastName)) return $"{label} last name can only contain letters and a single space between words.";
        if (user.Email.Length == 0) return $"{label} email is required.";
        if (!new EmailAddressAttribute().IsValid(user.Email)) return $"{label} email is not valid.";

        return null;
    }

    private static readonly Regex ProvisioningNameRegex = new(@"^[a-zA-Z]+(?: [a-zA-Z]+)*$");

    private async Task<List<string>> ProvisionTenantUsersAsync(Guid tenantId, Guid? centralSpaceId, TenantsTableDto tenantsTableDto)
    {
        var failures = new List<string>();
        var standardWorkspaceRoles = new List<string>
        {
            CustomRolesEnum.TA.ToString(),
            CustomRolesEnum.OM.ToString(),
            CustomRolesEnum.TD.ToString(),
            CustomRolesEnum.TU.ToString()
        };

        var usersToProvision = new List<(string Label, TenantProvisioningUserDto User, List<string> Roles)>();
        if (tenantsTableDto.SupportUser != null)
        {
            usersToProvision.Add(("Support user", tenantsTableDto.SupportUser, standardWorkspaceRoles));
        }
        if (tenantsTableDto.ClientFirstUser != null)
        {
            usersToProvision.Add(("Client first user", tenantsTableDto.ClientFirstUser, standardWorkspaceRoles));
        }

        foreach (var (label, user, roles) in usersToProvision)
        {
            try
            {
                var failure = await TenantsTableHelpers.ProvisionTenantUserAsync(
                    _userManager, _accountsDbContext, _logger, _userId, tenantId, centralSpaceId, user, roles);
                if (failure != null)
                {
                    failures.Add($"{label} email ({user.Email}): {failure}");
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Failed to provision {Label} in tenant {TenantId}.", label, tenantId);
                failures.Add($"{label} email ({user.Email}): Failed to provision the user.");
            }
        }

        return failures;
    }

    // Updates an existing tenant.
    public async Task<ServiceResponse<TenantsTableDto>> UpdateTenantAsync(TenantsTableDto tenantsTableDto)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = new ServiceResponse<TenantsTableDto>
        {
            Data = null,
            Message = "Failed to update tenant. Please try again"
        };

        try
        {
            // Validate tenant existence
            var tenant = await _unitOfWork.TenantRepo
                                          .GetByConditionAsync(w =>
                                            w.IsEditable == true &&
                                            w.IsDefault == false &&
                                            w.Id != _currentTenantService.CurrentTenantId &&
                                            w.Id == tenantsTableDto.Id)
                                          .SingleOrDefaultAsync();

            // Tenant does not exist
            if (tenant == null)
            {
                serviceResponse.Message = "Tenant does not exist";
                return serviceResponse;
            }

            if (tenant.ArchiveStatus == TenantArchiveStatusEnum.Deleted)
            {
                serviceResponse.StatusCode = 409;
                serviceResponse.Message = "Deleted tenant cannot be updated";
                return serviceResponse;
            }

            // Validate tenant uniqueness
            var tenantAlreadyExists = await _unitOfWork.TenantRepo
                                        .GetByConditionAsync(w =>
                                            w.Name.ToLower() == tenantsTableDto.Name.ToLower() &&
                                            w.Id != tenantsTableDto.Id)
                                        .FirstOrDefaultAsync();

            // Tenant already exists
            if (tenantAlreadyExists != null)
            {
                serviceResponse.StatusCode = 409;
                serviceResponse.Message = "A tenant with same Name already exists. Please enter a unique name";
                return serviceResponse;
            }

            // Trim dto' string props
            tenantsTableDto = TrimDtoStringPropsUtil.TrimDtoStringProps(tenantsTableDto);

            if (!SsoConfigHelpers.IsValidTenantDomain(tenantsTableDto.Domain))
            {
                serviceResponse.StatusCode = 400;
                serviceResponse.Message = "Enter a valid email domain (for example, company.com).";
                return serviceResponse;
            }

            if (tenantsTableDto.IsSSOEnabled == true && !tenant.IsSSOEnabled)
            {
                var ssoEnableRejectionReason = GetSsoEnableRejectionReason(tenantsTableDto.Domain, tenant);

                if (ssoEnableRejectionReason != null)
                {
                    serviceResponse.StatusCode = 400;
                    serviceResponse.Message = ssoEnableRejectionReason;
                    _logger.LogWarning("Single sign-on enablement blocked for TenantId {TenantId}: {Reason}", tenant.Id, ssoEnableRejectionReason);
                    return serviceResponse;
                }
            }

            // Default mapping 
            tenantsTableDto.Adapt(tenant);
            tenant.LastModifiedByUserId = _userId;
            tenant.LastModifiedOn = DateTimeOffset.UtcNow;

            // Additional mapping
            tenant.DbCredentials = (tenantsTableDto.DbUserId != null || tenantsTableDto.DbPwd != null)
                ? $"User ID={tenantsTableDto.DbUserId};Password={tenantsTableDto.DbPwd};"
                : tenant.DbCredentials;
            tenant.DbHost = (tenantsTableDto.DbHost != null || tenantsTableDto.DbPort != null)
                ? $"Host={tenantsTableDto.DbHost};Port={tenantsTableDto.DbPort};"
                : tenant.DbHost;

            // Update tenant
            _unitOfWork.TenantRepo.Update(tenant);

            // Update-Job failed
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            // Task successful
            serviceResponse.Data = tenant.Adapt<TenantsTableDto>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant updated successfully";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to update tenant.");
            return serviceResponse;
        }

        return serviceResponse;
    }

    private string? GetSsoEnableRejectionReason(string tenantDomain, Tenant tenant)
    {
        var storedConfig = SsoConfigHelpers.Parse(tenant.SSOConfigJson);

        if (storedConfig == null || string.IsNullOrWhiteSpace(storedConfig.ExternalTenantId))
        {
            return "Connect the identity provider from the tenant admin settings before enabling single sign-on.";
        }

        if (!SsoConfigHelpers.DoesAdminEmailMatchTenantDomain(_userEmail, tenantDomain))
        {
            return "The tenant's email domain must match your signed-in email domain before enabling single sign-on.";
        }

        return null;
    }

    public async Task<ServiceResponse<bool>> ArchiveTenantAsync(Guid id)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to archive tenant", 500);

        try
        {
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(w =>
                    w.IsEditable &&
                    !w.IsDefault &&
                    w.Id != _currentTenantService.CurrentTenantId &&
                    w.Id == id)
                .SingleOrDefaultAsync();

            if (tenant == null)
                return serviceResponse.Update("Tenant does not exist", 404);

            if (tenant.ArchiveStatus == TenantArchiveStatusEnum.Deleted)
                return serviceResponse.Update("Deleted tenant cannot be archived", 409);

            if (tenant.ArchiveStatus == TenantArchiveStatusEnum.Archived)
            {
                await TenantsTableHelpers.TerminateTenantUserSessionsAsync(_unitOfWork, tenant.Id);
                return serviceResponse.Update("Tenant archived", 200, true);
            }

            var archivedOn = DateTimeOffset.UtcNow;
            tenant.ArchiveStatus = TenantArchiveStatusEnum.Archived;
            tenant.ArchivedOn = archivedOn;
            tenant.LastModifiedByUserId = _userId;
            tenant.LastModifiedOn = archivedOn;
            _unitOfWork.TenantRepo.Update(tenant);

            var saved = false;
            try
            {
                await _unitOfWork.ExecuteInTransactionAsync(async () =>
                {
                    saved = await _unitOfWork.SaveAsync();
                    if (!saved) return;

                    await TenantsTableHelpers.TerminateTenantUserSessionsAsync(_unitOfWork, tenant.Id);
                });
            }
            catch (DbUpdateConcurrencyException)
            {
                _unitOfWork.TenantRepo.Detach(tenant);
                return serviceResponse.Update("Tenant changed while archiving. Please reload and try again.", 409);
            }

            if (!saved)
                return serviceResponse.Update("Failed to archive tenant", 500);

            await TrySendArchiveDeletionNoticeAsync(tenant.Id, tenant.Name, archivedOn);

            return serviceResponse.Update("Tenant archived", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to archive tenant {TenantId}.", id);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> RestoreTenantAsync(Guid id)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to restore tenant", 500);

        try
        {
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(w =>
                    w.IsEditable &&
                    !w.IsDefault &&
                    w.Id == id)
                .SingleOrDefaultAsync();

            if (tenant == null)
                return serviceResponse.Update("Tenant does not exist", 404);

            if (tenant.ArchiveStatus == TenantArchiveStatusEnum.Deleted)
                return serviceResponse.Update("Deleted tenant cannot be restored", 409);

            if (tenant.ArchiveStatus == TenantArchiveStatusEnum.Active)
                return serviceResponse.Update("Tenant restored", 200, true);

            tenant.ArchiveStatus = TenantArchiveStatusEnum.Active;
            tenant.ArchivedOn = null;
            tenant.LastModifiedByUserId = _userId;
            tenant.LastModifiedOn = DateTimeOffset.UtcNow;
            _unitOfWork.TenantRepo.Update(tenant);

            try
            {
                if (!await _unitOfWork.SaveAsync())
                    return serviceResponse.Update("Failed to restore tenant", 500);
            }
            catch (DbUpdateConcurrencyException)
            {
                _unitOfWork.TenantRepo.Detach(tenant);
                return serviceResponse.Update("Tenant changed while restoring. Please reload and try again.", 409);
            }

            return serviceResponse.Update("Tenant restored", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to restore tenant {TenantId}.", id);
            return serviceResponse;
        }
    }

    // Disable multiple tenants by their IDs.
    public async Task<ServiceResponse<bool>> DisableTenantsAsync(List<Guid> ids)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to disable tenants. Please try again"
        };

        try
        {
            // Validate tenants existence
            var tenants = await _unitOfWork.TenantRepo
                                            .GetByConditionAsync(w =>
                                                w.IsDefault == false &&
                                                w.ArchiveStatus == TenantArchiveStatusEnum.Active &&
                                                ids.Contains(w.Id))
                                            .ToListAsync();

            // Tenants do not exist
            if (tenants.Count == 0)
            {
                serviceResponse.Message = "Tenants do not exist";
                return serviceResponse;
            }

            // Disable tenants
            foreach (var tenant in tenants)
            {
                tenant.IsDisabled = true;
                tenant.LastModifiedByUserId = _userId;
                tenant.LastModifiedOn = DateTimeOffset.UtcNow;
            }

            // Update tenants
            _unitOfWork.TenantRepo.Update(tenants);

            // Update-Job failed
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            // Task successful
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenants disabled successfully";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to disable tenants.");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Deletes a tenant by its ID.
    public async Task<ServiceResponse<bool>> DeleteTenantAsync(Guid id)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to delete tenant. Please try again"
        };

        try
        {
            // Validate tenant existence
            var tenant = await _unitOfWork.TenantRepo
                                          .GetByConditionAsync(w =>
                                            w.IsEditable == true &&
                                            w.Id != _currentTenantService.CurrentTenantId &&
                                            w.Id == id)
                                          .SingleOrDefaultAsync();

            // Tenant does not exist
            if (tenant == null)
            {
                serviceResponse.Message = "Tenant does not exist";
                return serviceResponse;
            }

            if (tenant.ArchiveStatus == TenantArchiveStatusEnum.Deleted)
            {
                serviceResponse.StatusCode = 409;
                serviceResponse.Message = "Deleted tenant cannot be deleted";
                return serviceResponse;
            }

            // Cannot delete if its Default
            if (tenant.IsDefault)
            {
                serviceResponse.StatusCode = 409;
                serviceResponse.Message = "Cannot delete system default tenant";
                return serviceResponse;
            }

            if (!await _tenantPermanentDeletionService.PurgeTenantDataAsync(tenant.Id))
            {
                return serviceResponse;
            }

            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant deleted successfully";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to delete tenant {TenantId}.", id);
        }

        return serviceResponse;
    }

    private async Task TrySendArchiveDeletionNoticeAsync(Guid tenantId, string tenantName, DateTimeOffset archivedOn)
    {
        try
        {
            await TenantsTableHelpers.SendArchiveDeletionNoticeAsync(
                _unitOfWork,
                _emailService,
                _environmentConfig,
                _logger,
                tenantId,
                tenantName,
                archivedOn);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to send archive deletion notice for tenant {TenantId}.", tenantId);
        }
    }
}
