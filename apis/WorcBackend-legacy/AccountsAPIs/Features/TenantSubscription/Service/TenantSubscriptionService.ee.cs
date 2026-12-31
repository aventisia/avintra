namespace AccountsAPIs.Services;

public class TenantSubscriptionService : ITenantSubscriptionService
{
    private readonly IUnitOfWork _unitOfWork;
    private readonly ITopUpService _topUpService;
    private readonly ILogger<TenantSubscriptionService> _logger;
    private readonly IEmailService _emailService;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IAzureBlobStorageService _azureBlobStorageService;
    private readonly IAuthHelperService _authHelperService;
    private readonly string _jwt;
    private readonly Guid _userId;
    private readonly Guid _tenantId;
    private readonly string? _username;

    public TenantSubscriptionService(
        IUnitOfWork unitOfWork,
        ILogger<TenantSubscriptionService> logger,
        IHttpContextAccessor httpContextAccessor,
        ITopUpService topUpService,
        IEmailService emailService,
        EnvironmentConfig environmentConfig,
        ICurrentTenantService currentTenantService,
        IAzureBlobStorageService azureBlobStorageService,
        IAuthHelperService authHelperService)
    {
        _unitOfWork = unitOfWork;
        _logger = logger;

        // Extract user ID from JWT token claims for audit purposes
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());

        // Extract tenant ID from JWT token claims
        _tenantId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("tntid") ?? Guid.Empty.ToString());
        _username = httpContextAccessor.HttpContext?.User?.FindFirstValue("uname");
        _topUpService = topUpService;
        _emailService = emailService;
        _environmentConfig = environmentConfig;
        _currentTenantService = currentTenantService;
        _azureBlobStorageService = azureBlobStorageService;
        _authHelperService = authHelperService;
        _jwt = GetJwtOfRequestUtil.GetJwtOfRequest(httpContextAccessor.HttpContext) ?? "jwt-not-found";
    }

    // Retrieves all tenant subscriptions from the database including the creator user.
    public async Task<ServiceResponse<IEnumerable<TenantSubscriptionDto>>> GetAllTenantSubscriptionsAsync()
    {
        // Initialize ServiceResponse with Failed response
        var serviceResponse = new ServiceResponse<IEnumerable<TenantSubscriptionDto>>
        {
            Data = null,
            Message = "Failed to retrieve tenant subscriptions. Please try again."
        };

        try
        {

            // Fetch all tenant subscriptions with their related plan and creator user
            var subscriptions = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w =>
                    w.TenantId == _tenantId
                )
                .Include(i => i.Plan)
                .Include(i => i.CreatedByUser)
                .ToListAsync();


            // Map entities to DTOs
            serviceResponse.Data = subscriptions.Adapt<IEnumerable<TenantSubscriptionDto>>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant subscriptions retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while retrieving tenant subscriptions.");
        }

        return serviceResponse;
    }

    // Retrieves a single tenant subscription by its unique ID.
    public async Task<ServiceResponse<TenantSubscriptionDto>> GetTenantSubscriptionByIdAsync(Guid tenantSubscriptionId)
    {
        // Initialize ServiceResponse with Failed response
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to retrieve the tenant subscription. Please try again."
        };

        try
        {

            // Query tenant subscription by ID with related plan and creator
            var subscription = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w => w.Id == tenantSubscriptionId)
                .Include(i => i.Plan)
                .Include(i => i.CreatedByUser)
                .SingleOrDefaultAsync();

            if (subscription == null)
            {
                _logger.LogWarning("No tenant subscription found with ID: {TenantSubscriptionId}", tenantSubscriptionId);
                serviceResponse.Message = "Tenant subscription not found.";
                return serviceResponse;
            }


            serviceResponse.Data = subscription.Adapt<TenantSubscriptionDto>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant subscription retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while retrieving tenant subscription with ID: {TenantSubscriptionId}", tenantSubscriptionId);
        }

        return serviceResponse;
    }

    // Creates a new tenant subscription if it doesn't already exist for the tenant and plan.
    public async Task<ServiceResponse<TenantSubscriptionDto>> CreateTenantSubscriptionAsync(TenantSubscriptionDto tenantSubscriptionDto)
    {
        // Initialize ServiceResponse with Failed response
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to create tenant subscription. Please try again later."
        };

        TenantSubscriptionDto? createdSubscription = null;
        try
        {
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync(TenantSubscriptionHelpers.TenantPlanLockKey(_tenantId));

                // Check if subscription already exists for tenant (assuming you have tenant info in DTO or context)
                var existingSubscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w => w.PlanId == tenantSubscriptionDto.PlanId && w.Id == tenantSubscriptionDto.Id)
                    .SingleOrDefaultAsync();

                if (existingSubscription != null)
                {
                    _logger.LogWarning("Tenant subscription for PlanId {PlanId} already exists.", tenantSubscriptionDto.PlanId);
                    serviceResponse.Message = "Tenant subscription already exists for this plan.";
                    serviceResponse.StatusCode = 409;
                    return;
                }

                // Retrieve the subscription plan by its ID and return an error if not found
                var subscriptionPlan = await _unitOfWork.SubscriptionPlanRepo
                    .GetByConditionAsync(w => w.Id == tenantSubscriptionDto.PlanId)
                    .SingleOrDefaultAsync();

                if (subscriptionPlan == null)
                {
                    _logger.LogWarning("Subscription plan not found for PlanId: {PlanId}.", tenantSubscriptionDto.PlanId);
                    serviceResponse.Message = "Subscription plan not found.";
                    return;
                }

                var downgradeLimitError = await GetDowngradeLimitErrorAsync(subscriptionPlan);
                if (downgradeLimitError != null)
                {
                    serviceResponse.Message = downgradeLimitError;
                    serviceResponse.StatusCode = 400;
                    return;
                }

                // Ensure string properties in the DTO are trimmed
                tenantSubscriptionDto = TrimDtoStringPropsUtil.TrimDtoStringProps(tenantSubscriptionDto);

                // If TenantId is not provided, set it to the default tenant ID
                if (tenantSubscriptionDto.TenantId == Guid.Empty || tenantSubscriptionDto.TenantId == null)
                {
                    tenantSubscriptionDto.TenantId = _tenantId;
                }

                // Map DTO to entity
                var newSubscription = tenantSubscriptionDto.Adapt<TenantSubscription>();
                newSubscription.MaxCredits = subscriptionPlan.MaxCredits;
                newSubscription.TenantId = _tenantId;
                newSubscription.MaxPublishedItems = 0;
                newSubscription.MaxSpaces = subscriptionPlan.MaxSpaces;
                newSubscription.MaxUsers = subscriptionPlan.MaxUsers;
                newSubscription.StorageLimitMB = subscriptionPlan.StorageLimitMB;
                newSubscription.HistoryRetentionDays = subscriptionPlan.HistoryRetentionDays;

                // Set audit fields
                newSubscription.CreatedByUserId = _userId;
                newSubscription.LastModifiedByUserId = _userId;

                // Insert the new subscription
                await _unitOfWork.TenantSubscriptionRepo.InsertAsync(newSubscription);

                // Save changes to database
                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Failed to persist new tenant subscription for PlanId: {PlanId}", tenantSubscriptionDto.PlanId);
                    return;
                }


                createdSubscription = newSubscription.Adapt<TenantSubscriptionDto>();
            });

            if (createdSubscription != null)
            {
                serviceResponse.Data = createdSubscription;
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "Tenant subscription created successfully.";
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Unexpected error occurred while creating tenant subscription for PlanId: {PlanId}", tenantSubscriptionDto.PlanId);
        }

        return serviceResponse;
    }

    // Updates an existing tenant subscription.
    public async Task<ServiceResponse<TenantSubscriptionDto>> UpdateTenantSubscriptionAsync(TenantSubscriptionDto tenantSubscriptionDto)
    {
        // Initialize ServiceResponse with Failed response
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to update tenant subscription. Please try again."
        };

        TenantSubscriptionDto? updatedSubscription = null;
        try
        {
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync(TenantSubscriptionHelpers.TenantPlanLockKey(_tenantId));

                // Retrieve existing subscription from DB
                var existingSubscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w => w.Id == tenantSubscriptionDto.Id)
                    .Include(i => i.Plan)
                    .SingleOrDefaultAsync();

                if (existingSubscription == null)
                {
                    _logger.LogWarning("Tenant subscription not found with ID: {TenantSubscriptionId}", tenantSubscriptionDto.Id);
                    serviceResponse.Message = "Tenant subscription not found.";
                    return;
                }

                var targetPlanId = tenantSubscriptionDto.PlanId != Guid.Empty
                    ? tenantSubscriptionDto.PlanId
                    : existingSubscription.PlanId;
                var planChanged = targetPlanId != existingSubscription.PlanId;
                var activatesSubscription = tenantSubscriptionDto.IsActive && !existingSubscription.IsActive;
                SubscriptionPlan? targetPlan = null;
                if (planChanged || activatesSubscription)
                {
                    targetPlan = planChanged
                        ? await _unitOfWork.SubscriptionPlanRepo
                            .GetByConditionAsync(w => w.Id == targetPlanId)
                            .SingleOrDefaultAsync()
                        : existingSubscription.Plan;
                    if (targetPlan == null)
                    {
                        serviceResponse.Message = "Subscription plan not found.";
                        return;
                    }

                    var downgradeLimitError = await GetDowngradeLimitErrorAsync(targetPlan);
                    if (downgradeLimitError != null)
                    {
                        serviceResponse.Message = downgradeLimitError;
                        serviceResponse.StatusCode = 400;
                        return;
                    }
                }

                // Ensure string properties in the DTO are trimmed
                tenantSubscriptionDto = TrimDtoStringPropsUtil.TrimDtoStringProps(tenantSubscriptionDto);

                // If TenantId is not provided, set it to the default tenant ID
                if (tenantSubscriptionDto.TenantId == Guid.Empty || tenantSubscriptionDto.TenantId == null)
                {
                    tenantSubscriptionDto.TenantId = _tenantId;
                }

                // Map updated data onto existing entity
                tenantSubscriptionDto.Adapt(existingSubscription);
                existingSubscription.TenantId = _tenantId;
                existingSubscription.PlanId = targetPlanId;
                if (targetPlan != null)
                {
                    existingSubscription.PlanId = targetPlan.Id;
                    existingSubscription.Plan = targetPlan;
                    existingSubscription.MaxCredits = targetPlan.MaxCredits;
                    existingSubscription.MaxPublishedItems = 0;
                    existingSubscription.MaxSpaces = targetPlan.MaxSpaces;
                    existingSubscription.MaxUsers = targetPlan.MaxUsers;
                    existingSubscription.StorageLimitMB = targetPlan.StorageLimitMB;
                    existingSubscription.HistoryRetentionDays = targetPlan.HistoryRetentionDays;
                }

                // Update audit fields
                existingSubscription.LastModifiedByUserId = _userId;

                // Update the subscription entity
                _unitOfWork.TenantSubscriptionRepo.Update(existingSubscription);

                // Persist changes
                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Failed to save changes for tenant subscription ID: {TenantSubscriptionId}", tenantSubscriptionDto.Id);
                    return;
                }


                updatedSubscription = existingSubscription.Adapt<TenantSubscriptionDto>();
            });

            if (updatedSubscription != null)
            {
                serviceResponse.Data = updatedSubscription;
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "Tenant subscription updated successfully.";
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while updating tenant subscription with ID: {TenantSubscriptionId}", tenantSubscriptionDto.Id);
        }

        return serviceResponse;
    }

    // Deletes a tenant subscription by its unique ID.
    public async Task<ServiceResponse<bool>> DeleteTenantSubscriptionAsync(Guid tenantSubscriptionId)
    {
        // Initialize ServiceResponse with Failed response
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to delete tenant subscription. Please try again later."
        };

        try
        {

            // Fetch subscription to ensure existence
            var subscription = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w => w.Id == tenantSubscriptionId)
                .SingleOrDefaultAsync();

            if (subscription == null)
            {
                _logger.LogWarning("No tenant subscription found with ID: {TenantSubscriptionId}", tenantSubscriptionId);
                serviceResponse.Message = "Tenant subscription not found.";
                return serviceResponse;
            }

            // Delete subscription
            _unitOfWork.TenantSubscriptionRepo.Delete(subscription);

            // Persist changes
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to delete tenant subscription with ID: {TenantSubscriptionId}", tenantSubscriptionId);
                return serviceResponse;
            }

            _logger.LogInformation("Tenant subscription with ID: {TenantSubscriptionId} deleted.", tenantSubscriptionId);

            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant subscription deleted successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Unexpected error occurred while deleting tenant subscription with ID: {TenantSubscriptionId}", tenantSubscriptionId);
        }

        return serviceResponse;
    }

    // Deletes multiple tenant subscriptions by their unique IDs.
    public async Task<ServiceResponse<bool>> DeleteTenantSubscriptionsAsync(List<Guid> tenantSubscriptionIds)
    {
        // Initialize ServiceResponse with Failed response
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to delete tenant subscriptions. Please try again later."
        };

        try
        {

            // Fetch subscriptions to delete
            var subscriptions = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w => tenantSubscriptionIds.Contains(w.Id))
                .ToListAsync();

            if (subscriptions == null || subscriptions.Count == 0)
            {
                _logger.LogWarning("No matching tenant subscriptions found to delete.");
                serviceResponse.Message = "No matching tenant subscriptions found.";
                return serviceResponse;
            }

            // Delete subscriptions in bulk
            _unitOfWork.TenantSubscriptionRepo.Delete(subscriptions);

            // Save changes
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to delete tenant subscriptions in bulk.");
                return serviceResponse;
            }


            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant subscriptions deleted successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while bulk deleting tenant subscriptions.");
        }

        return serviceResponse;
    }

    private async Task<string?> GetDeferredProfileErrorAsync(TenantSubscriptionPurchaseDto tenantSubscriptionPurchaseDto, SubscriptionPlan subscriptionPlan, AccountUser? currentUser)
    {
        if (subscriptionPlan.Price <= 0)
            return null;

        if ((string.IsNullOrWhiteSpace(tenantSubscriptionPurchaseDto.FirstName) && string.IsNullOrWhiteSpace(currentUser?.FirstName)) ||
            (string.IsNullOrWhiteSpace(tenantSubscriptionPurchaseDto.LastName) && string.IsNullOrWhiteSpace(currentUser?.LastName)))
            return "First name and last name are required to purchase this plan.";

        var tenant = await _unitOfWork.TenantRepo.GetByConditionAsync(w => w.Id == _tenantId).FirstOrDefaultAsync();
        if (tenant == null || await TenantSetupHelpers.IsSetupPendingAsync(_unitOfWork, tenant))
            return "Complete organization setup before purchasing this plan.";

        if (tenant.Country == CountriesEnum.India && subscriptionPlan.Currency != CurrencyTypesEnum.INR)
            return "Billing in India requires an INR plan. Choose the plan again in INR.";

        return null;
    }

    private (string ContactPerson, bool NameChanged) ApplyContactName(TenantSubscriptionPurchaseDto tenantSubscriptionPurchaseDto, AccountUser user)
    {
        var firstName = string.IsNullOrWhiteSpace(tenantSubscriptionPurchaseDto.FirstName)
            ? user.FirstName
            : CapitalizeFirstLetterUtil.CapitalizeFirstLetter(tenantSubscriptionPurchaseDto.FirstName);
        var lastName = string.IsNullOrWhiteSpace(tenantSubscriptionPurchaseDto.LastName)
            ? user.LastName
            : CapitalizeFirstLetterUtil.CapitalizeFirstLetter(tenantSubscriptionPurchaseDto.LastName);

        var nameChanged = firstName != user.FirstName || lastName != user.LastName;
        if (nameChanged)
        {
            user.FirstName = firstName;
            user.LastName = lastName;
            user.LastModifiedByUserId = _userId;
            _unitOfWork.AccountUserRepo.Update(user);
        }

        var contactPerson = $"{firstName} {lastName}".Trim();
        return (string.IsNullOrWhiteSpace(contactPerson) ? user.UserName ?? string.Empty : contactPerson, nameChanged);
    }

    private async Task<(bool Saved, bool NameChanged)> EnsureBillingDetailAsync(
        TenantSubscription tenantSubscription,
        TenantSubscriptionPurchaseDto tenantSubscriptionPurchaseDto,
        AccountUser? user)
    {
        var contactPerson = string.Empty;
        var nameChanged = false;
        if (user != null)
        {
            (contactPerson, nameChanged) = ApplyContactName(tenantSubscriptionPurchaseDto, user);
        }

        var billingDetail = await _unitOfWork.BillingDetailRepo
            .GetByConditionAsync(w => w.TenantId == _tenantId)
            .OrderByDescending(o => o.CreatedOn)
            .FirstOrDefaultAsync();

        if (billingDetail == null)
        {
            var newBillingDetail = tenantSubscriptionPurchaseDto.Adapt<BillingDetail>();
            newBillingDetail.TenantId = _tenantId;
            newBillingDetail.SubscriptionId = tenantSubscription.Id;
            newBillingDetail.BillingEmail = user?.UserName;
            newBillingDetail.ContactPerson = string.IsNullOrWhiteSpace(contactPerson) ? null : contactPerson;
            newBillingDetail.CreatedByUserId = _userId;
            newBillingDetail.LastModifiedByUserId = _userId;

            await _unitOfWork.BillingDetailRepo.InsertAsync(newBillingDetail);
        }
        else
        {
            var billingDetailChanged = false;

            if (billingDetail.SubscriptionId != tenantSubscription.Id)
            {
                billingDetail.SubscriptionId = tenantSubscription.Id;
                billingDetailChanged = true;
            }

            if (!string.IsNullOrWhiteSpace(contactPerson) && billingDetail.ContactPerson != contactPerson)
            {
                billingDetail.ContactPerson = contactPerson;
                billingDetailChanged = true;
            }

            if (string.IsNullOrWhiteSpace(billingDetail.BillingEmail) && !string.IsNullOrWhiteSpace(user?.UserName))
            {
                billingDetail.BillingEmail = user!.UserName;
                billingDetailChanged = true;
            }

            if (billingDetail.AddressLine1 != tenantSubscriptionPurchaseDto.AddressLine1 ||
                billingDetail.AddressLine2 != tenantSubscriptionPurchaseDto.AddressLine2 ||
                billingDetail.City != tenantSubscriptionPurchaseDto.City ||
                billingDetail.PostalCode != tenantSubscriptionPurchaseDto.PostalCode ||
                billingDetail.State != tenantSubscriptionPurchaseDto.State ||
                billingDetail.Country != tenantSubscriptionPurchaseDto.Country ||
                billingDetail.IsWillingToFileGst != tenantSubscriptionPurchaseDto.IsWillingToFileGst ||
                billingDetail.GstNumber != tenantSubscriptionPurchaseDto.GstNumber)
            {
                billingDetail.AddressLine1 = tenantSubscriptionPurchaseDto.AddressLine1;
                billingDetail.AddressLine2 = tenantSubscriptionPurchaseDto.AddressLine2;
                billingDetail.City = tenantSubscriptionPurchaseDto.City;
                billingDetail.PostalCode = tenantSubscriptionPurchaseDto.PostalCode;
                billingDetail.State = tenantSubscriptionPurchaseDto.State;
                billingDetail.Country = tenantSubscriptionPurchaseDto.Country;
                billingDetail.IsWillingToFileGst = tenantSubscriptionPurchaseDto.IsWillingToFileGst;
                billingDetail.GstNumber = tenantSubscriptionPurchaseDto.GstNumber;
                billingDetailChanged = true;
            }

            if (billingDetailChanged)
            {
                billingDetail.LastModifiedByUserId = _userId;
                billingDetail.LastModifiedOn = DateTimeOffset.UtcNow;
                _unitOfWork.BillingDetailRepo.Update(billingDetail);
            }
        }

        if (!await _unitOfWork.SaveAsync(checkHasChanges: true))
        {
            _logger.LogError("Failed to persist billing details for TenantId: {TenantId}.", _tenantId);
            return (false, nameChanged);
        }

        return (true, nameChanged);
    }

    private async Task SyncUserNameToOtherDbsAsync(AccountUser user)
    {
        if (!await _authHelperService.CreateOrUpdateUserInOtherDbsAsync(user, CrudTypesEnum.Update, _jwt))
            _logger.LogError("Failed to sync the updated name to other databases. UserId={UserId}", user.Id);
    }

    private async Task<bool> HasPendingSubscriptionPaymentAsync()
    {
        var hasPendingBilling = await _unitOfWork.BillingHistoryRepo
            .GetByConditionAsync(w =>
                w.TenantId == _tenantId &&
                w.PaymentStatus == PaymentStatusTypesEnum.Created &&
                w.Type == CreditTypesEnum.Subscription)
            .AnyAsync();

        if (hasPendingBilling) return true;

        return await _unitOfWork.TenantSubscriptionRepo
            .GetByConditionAsync(w =>
                w.TenantId == _tenantId &&
                w.Status == SubscriptionStatusTypesEnum.Initiated &&
                !w.IsActive &&
                w.Plan!.Type != SubscriptionPlanTypeEnum.Starter)
            .AnyAsync();
    }

    // Creates a new tenant subscription if it doesn't already exist for the tenant and plan.
    public async Task<ServiceResponse<TenantSubscriptionDto>> PurchaseTenantSubscriptionPlanAsync(TenantSubscriptionPurchaseDto tenantSubscriptionPurchaseDto)
    {
        // Initialize ServiceResponse with Failed response
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to process tenant subscription purchase. Please try again later.",
        };

        try
        {
            // Check if the tenant has indicated willingness to file GST but has not provided a GST number
            if (tenantSubscriptionPurchaseDto.IsWillingToFileGst && string.IsNullOrEmpty(tenantSubscriptionPurchaseDto.GstNumber))
            {
                _logger.LogWarning("GST number is missing for the tenant subscription purchase. TenantId: {TenantId}, PlanId: {PlanId}. The tenant has indicated willingness to file GST but no GST number was provided.",
                                    tenantSubscriptionPurchaseDto.TenantId, tenantSubscriptionPurchaseDto.PlanId);
                serviceResponse.Message = "A GST number is required to proceed with the subscription purchase, as the tenant is willing to file GST.";
                return serviceResponse;
            }


            // Retrieve the subscription plan by its ID and return an error if not found
            var subscriptionPlan = await _unitOfWork.SubscriptionPlanRepo
                .GetByConditionAsync(w => w.Id == tenantSubscriptionPurchaseDto.PlanId)
                .SingleOrDefaultAsync();

            if (subscriptionPlan == null)
            {
                _logger.LogWarning("Subscription plan not found for PlanId: {PlanId}.", tenantSubscriptionPurchaseDto.PlanId);
                serviceResponse.Message = "Subscription plan not found.";
                return serviceResponse;
            }

            // Trim string properties in the DTO to eliminate any unnecessary whitespace
            tenantSubscriptionPurchaseDto = TrimDtoStringPropsUtil.TrimDtoStringProps(tenantSubscriptionPurchaseDto);

            var hasActivePaidPlan = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w => w.TenantId == _tenantId && w.IsActive && w.Status == SubscriptionStatusTypesEnum.Active && w.Plan.Price > 0)
                .AnyAsync();
            if (hasActivePaidPlan)
            {
                serviceResponse.Message = "Your organization already has an active paid plan. Use Upgrade Plan in the Workspace billing settings to change it.";
                return serviceResponse;
            }

            var currentUser = await _unitOfWork.AccountUserRepo.GetByConditionAsync(w => w.Id == _userId).FirstOrDefaultAsync();

            var deferredProfileError = await GetDeferredProfileErrorAsync(tenantSubscriptionPurchaseDto, subscriptionPlan, currentUser);
            if (deferredProfileError != null)
            {
                serviceResponse.Message = deferredProfileError;
                return serviceResponse;
            }

            TenantSubscription tenantSubscription = null!;
            var subscriptionSaved = false;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync(TenantSubscriptionHelpers.TenantPlanLockKey(_tenantId));

                var downgradeLimitError = await GetDowngradeLimitErrorAsync(subscriptionPlan);
                if (downgradeLimitError != null)
                {
                    serviceResponse.Message = downgradeLimitError;
                    serviceResponse.StatusCode = 400;
                    return;
                }

                // Fetch existing tenant subscription (if any), including plan and creator information
                var existingTenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w => w.TenantId == _tenantId && !w.IsActive)
                    .FirstOrDefaultAsync();

                // IMPORTANT NOTE:
                // For condition to check existing subscription: Since tenant should have only one active
                // subscription at max so if tenant has no active subscription then means onboarding is not completed yet
                // user is yet to purchase first free/paid plan.
                //
                // With above logic even if user comes after few days of half completed onboarding still they will be able to use the same
                // onboarding flow without any issues.
                //
                // Once user has completed onboarding, then there will always be an 1 active subscription at
                // any point of time even that subscription's status is expired. Users will be able to login even if subscription
                // is expired they won't be able to access any paid features. In future, we may downgrade user's subscription to
                // free Starter plan automatically once subscription is expired. In that case also there will be always one active subscription.

                // If no existing subscription, initialize a new one
                tenantSubscription = existingTenantSubscription == null
                                        ? tenantSubscriptionPurchaseDto.Adapt<TenantSubscription>()
                                        : existingTenantSubscription;

                // Map entity and dto properties as per Pro plan requirements
                tenantSubscription.Frequency = tenantSubscriptionPurchaseDto.Frequency;
                tenantSubscription.Status = SubscriptionStatusTypesEnum.Initiated;
                tenantSubscription.PlanId = tenantSubscriptionPurchaseDto.PlanId;
                tenantSubscription.IsActive = false;
                tenantSubscription.TenantId = _tenantId;
                tenantSubscription.NextBillingDate = DateTime.UtcNow.Date;
                tenantSubscription.MaxCredits = subscriptionPlan.MaxCredits;
                tenantSubscription.MaxPublishedItems = 0;
                tenantSubscription.MaxSpaces = subscriptionPlan.MaxSpaces;
                tenantSubscription.MaxUsers = subscriptionPlan.MaxUsers;
                tenantSubscription.StorageLimitMB = subscriptionPlan.StorageLimitMB;
                tenantSubscription.HistoryRetentionDays = subscriptionPlan.HistoryRetentionDays;
                tenantSubscription.LastModifiedByUserId = _userId;

                // If plan is Starter, activate immediately
                if (subscriptionPlan.Type == SubscriptionPlanTypeEnum.Starter)
                {
                    tenantSubscription.Status = SubscriptionStatusTypesEnum.Active;
                    tenantSubscription.IsActive = true;
                    // Since Starter plan starts immediately, need to set NextBillingDate accordingly.
                    tenantSubscription.NextBillingDate = tenantSubscriptionPurchaseDto.Frequency == SubscriptionFrequenciesEnum.Monthly
                                                            ? DateTime.UtcNow.Date.AddMonths(1)
                                                            : DateTime.UtcNow.Date.AddYears(1);
                }

                // Insert tenant subscription if new
                if (existingTenantSubscription == null)
                {
                    tenantSubscription.CreatedByUserId = _userId;
                    await _unitOfWork.TenantSubscriptionRepo.InsertAsync(tenantSubscription);
                }
                else
                {
                    _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);
                }

                // Save changes to the database
                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Failed to persist tenant subscription for PlanId: {PlanId}", tenantSubscriptionPurchaseDto.PlanId);
                    return;
                }

                subscriptionSaved = true;
            });
            if (!subscriptionSaved) return serviceResponse;

            var (billingDetailSaved, nameChanged) = await EnsureBillingDetailAsync(
                tenantSubscription, tenantSubscriptionPurchaseDto, currentUser);
            if (!billingDetailSaved)
            {
                return serviceResponse;
            }

            if (nameChanged && currentUser != null)
                await SyncUserNameToOtherDbsAsync(currentUser);

            string? razorpayOrderId = null;

            if (subscriptionPlan.Type != SubscriptionPlanTypeEnum.Starter)
            {
                // Fetch the tenant details from the database using the Tenant ID
                var tenant = await _unitOfWork.TenantRepo.GetByConditionAsync(w => w.Id == _tenantId).FirstAsync();

                // Create a new Top-up order (non-recurring payment) using the top-up service
                var subscriptionOrder = await _topUpService.CreateTopUpAsync(new RazorpayOrderRequestDto()
                {
                    Amount = subscriptionPlan.Price,
                    Currency = subscriptionPlan.Currency,
                    Credits = 0,
                    IncludeTax = true,
                    Type = CreditTypesEnum.Subscription,
                    SubscriptionId = tenantSubscription.Id
                });

                // Check if the subscription order creation was successful
                if (subscriptionOrder?.Data != null || subscriptionOrder.StatusCode == 200)
                {
                    razorpayOrderId = subscriptionOrder.Data.RazorpayId;
                    _logger.LogInformation("Razorpay subscription created successfully for Tenant {TenantId}. Razorpay Order ID: {RazorpayOrderId}",
                                           tenant.Id, razorpayOrderId);
                }
                else
                {
                    _logger.LogWarning("Failed to update Razorpay subscription for Tenant {TenantId}. Reason: {Message}",
                                       tenantSubscription.TenantId, subscriptionOrder?.Message ?? "Unknown error");
                    serviceResponse.Message = subscriptionOrder.Message;
                    return serviceResponse;
                }

                tenantSubscription.IsRecurringPayment = tenantSubscriptionPurchaseDto.IsRecurringPayment;
                tenantSubscription.LastModifiedByUserId = _userId;
                tenantSubscription.NextBillingDate = DateTime.UtcNow.Date; // Not setting next billing date until payment is successful

                // Update the new subscription into the repository
                _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);

                // Save changes to the database
                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Failed to persist new tenant subscription for PlanId: {PlanId}", tenantSubscriptionPurchaseDto.PlanId);
                    return serviceResponse;
                }
            }
            else
            {
                // Create and assign initial credits for the tenant based on the subscription
                var newTenantCredit = new TenantCredit()
                {
                    CreditedOn = DateTime.UtcNow.Date,
                    ExpiredOn = DateTime.UtcNow.Date.AddMonths(1),
                    SubscriptionId = tenantSubscription.Id,
                    AvailableCredits = subscriptionPlan.MaxCredits,
                    Type = CreditTypesEnum.Subscription,
                    TenantId = _tenantId,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId
                };

                // Save tenant credit to the database
                await _unitOfWork.TenantCreditRepo.InsertAsync(newTenantCredit);

                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Unable to persist tenant credit. TenantId: {TenantId}, TenantCreditId: {TenantCreditId}", _tenantId, newTenantCredit.Id);
                    return serviceResponse;
                }


                // If the subscription plan is not 'Starter', check and update existing tenant credits
                var tenantCredits = await _unitOfWork.TenantCreditRepo
                    .GetByConditionAsync(w =>
                        w.Id != newTenantCredit.Id &&
                        w.TenantId == _tenantId &&
                        w.ExpiredOn.Date >= DateTimeOffset.UtcNow.Date
                    )
                    .ToListAsync();

                if (tenantCredits.Any())
                {
                    foreach (var tenantCredit in tenantCredits)
                    {
                        tenantCredit.ExpiredOn = DateTime.UtcNow.Date.AddDays(-1);
                        tenantCredit.LastModifiedByUserId = _userId;

                        // Update the expired tenant credits in the repository
                        _unitOfWork.TenantCreditRepo.Update(tenantCredit);
                    }

                    if (!await _unitOfWork.SaveAsync())
                    {
                        _logger.LogError("Unable to update tenant credits expiration. TenantId: {TenantId}", _tenantId);
                        return serviceResponse;
                    }
                }
            }


            // Map the tenant subscription entity to a DTO for response
            var tenantSubscriptionDto = tenantSubscription.Adapt<TenantSubscriptionDto>();
            tenantSubscriptionDto.RazorpayOrderId = razorpayOrderId;

            // Set the service response with the DTO and success metadata
            serviceResponse.Data = tenantSubscriptionDto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant subscription completed successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An unexpected error occurred while purchasing tenant subscription for PlanId: {PlanId}", tenantSubscriptionPurchaseDto.PlanId);
        }

        return serviceResponse;
    }

    // Retrieves the current subscription plan for a tenant.
    public async Task<ServiceResponse<SubscriptionDashboardDto>> GetCurrentTenantSubscriptionPlanAsync()
    {
        // Initialize the response object with failure message by default
        var serviceResponse = new ServiceResponse<SubscriptionDashboardDto>
        {
            Data = null,
            Message = "Failed to retrieve the current tenant subscription plan. Please try again."
        };

        try
        {
            // Log information about the process of fetching the current tenant's subscription plan

            // Initialize an empty SubscriptionDashboardDto to store subscription data
            SubscriptionDashboardDto? subscriptionDashboardDto = new();

            // Fetch the current tenant's active subscription, considering user and tenant constraints
            var tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w =>
                    w.IsActive &&
                    w.TenantId == _tenantId
                )
                .Include(i => i.Plan)
                .Include(i => i.CreatedByUser)
                .FirstOrDefaultAsync();

            // If no subscription is found, log a warning and return a failure message
            if (tenantSubscription == null)
            {
                _logger.LogWarning("No active subscription found for tenant ID: {TenantId}", _tenantId);
                serviceResponse.Message = "No subscription plan found for the current tenant.";
                return serviceResponse;
            }

            // Query to get all negative and positive credits, including expired negative credits
            double availableCredits = await _unitOfWork.TenantCreditRepo
                .GetByConditionAsync(w =>
                    w.TenantId == _tenantId &&
                    w.ExpiredOn.Date > DateTimeOffset.UtcNow.Date
                )
                .SumAsync(sm => sm.AvailableCredits);

            // Fetch the latest billing details for the current tenant
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(w => w.Id == _tenantId)
                .FirstOrDefaultAsync();

            // Extract the current subscription plan for easier reference
            var currentPlan = tenantSubscription.Plan;
            SubscriptionPlan? pendingPlan = null;
            if (tenantSubscription.PendingPlanId.HasValue)
            {
                pendingPlan = await _unitOfWork.SubscriptionPlanRepo
                    .GetByConditionAsync(w => w.Id == tenantSubscription.PendingPlanId.Value)
                    .FirstOrDefaultAsync();
            }
            var sizeInBytes = await _azureBlobStorageService.GetContainerSizeAsync(_currentTenantService.CurrentTenantContainerName);
            var sizeInMB = Math.Ceiling((double)sizeInBytes / (1024 * 1024)); // Apply ceiling first

            if (currentPlan != null)
            {
                var effectiveMaxSpaces = _environmentConfig.IsCommunityDeployment ? 1 : currentPlan.MaxSpaces;
                var effectiveHistoryRetentionDays = HistoryRetentionUtil.GetEffectiveRetentionDays(_environmentConfig.IsCommunityDeployment, tenantSubscription.HistoryRetentionDays);

                // Populate the subscription plan details for the dashboard
                subscriptionDashboardDto.CurrentPlan = new CurrentSubscriptionPlanDto()
                {
                    PlanId = currentPlan.Id,
                    PlanName = currentPlan.Name,
                    PlanType = currentPlan.Type,
                    SubscriptionId = tenantSubscription.Id,
                    Frequency = tenantSubscription.Frequency,
                    PendingPlanId = tenantSubscription.PendingPlanId,
                    PendingFrequency = tenantSubscription.PendingFrequency,
                    Price = currentPlan.Price,
                    Currency = currentPlan.Currency,
                    AvailableCredits = availableCredits,
                    ExpiredOn = tenantSubscription.NextBillingDate,
                    IsActive = tenantSubscription.NextBillingDate.Date > DateTimeOffset.UtcNow.Date,
                    IsRecurringPayment = tenantSubscription.IsRecurringPayment,
                    RazorpaySubscriptionId = tenantSubscription?.RazorpaySubscriptionId,
                    Feature = new CurrentSubscriptionPlanDetailDto()
                    {
                        StorageLimitMB = currentPlan.StorageLimitMB,
                        MaxSpaces = effectiveMaxSpaces,
                        MaxUsers = currentPlan.MaxUsers,
                        MaxCredits = currentPlan.MaxCredits,
                        HistoryRetentionDays = effectiveHistoryRetentionDays,
                        MaxPublishedItems = 0
                    },
                    // TODO: Calculate the resource usage dynamically based on actual usage data
                    // Currently, all resource usage values are set to 0.
                    Usage = new List<ResourceUsageDto>()
                    {
                        new ResourceUsageDto()
                        {
                            ResourceName = "PublishedItems",
                            Used = 0,
                            Limit = 0,
                            Unit = "number"
                        },
                        new ResourceUsageDto()
                        {
                            ResourceName = "Spaces",
                            Used = await _unitOfWork.SpaceRepo.GetByConditionAsync(w=>w.TenantId == _tenantId).CountAsync(),
                            Limit = effectiveMaxSpaces,
                            Unit = "number"
                        },
                        new ResourceUsageDto()
                        {

                            ResourceName = "Storage",
                            Used = sizeInMB,
                            Limit = currentPlan.StorageLimitMB,
                            Unit = "MB"
                        }
                    },
                };
            }

            var subscriptionFee = pendingPlan?.Price ?? currentPlan.Price;

            // Calculate the tax (18% of the subscription fee)
            var tax = subscriptionFee * 0.18m;  // 'm' denotes decimal literal

            // Calculate the total amount (subscription fee + tax)
            var totalAmount = subscriptionFee + tax;
            // Check if the NextBillingDate is not set (i.e., it's null)
            if (tenantSubscription?.NextBillingDate == null) // TO CHECK
            {
                // If the subscription frequency is Monthly, set the NextBillingDate to 1 month after the CreatedOn date
                // Otherwise, if it's Annual, set the NextBillingDate to 1 year after the CreatedOn date
                tenantSubscription.NextBillingDate = tenantSubscription.Frequency == SubscriptionFrequenciesEnum.Monthly
                    ? tenantSubscription.CreatedOn.AddMonths(1).Date
                    : tenantSubscription.CreatedOn.AddYears(1).Date;
            }

            // Populate the next payment details
            subscriptionDashboardDto.NextPayment = new NextPaymentDetailDto()
            {
                DueDate = tenantSubscription.NextBillingDate, // TO CHECK
                SubscriptionFee = subscriptionFee,
                Tax = tax,
                TotalAmount = totalAmount,
            };


            // Populate the service response with the subscription data and a success message
            serviceResponse.Data = subscriptionDashboardDto;
            serviceResponse.StatusCode = 200; // HTTP OK
            serviceResponse.Message = "Current tenant subscription plan retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while retrieving the current tenant subscription plan for tenant ID: {TenantId}", _tenantId);
        }

        // Return the service response (success or failure)
        return serviceResponse;
    }

    private async Task<string?> GetDowngradeLimitErrorAsync(SubscriptionPlan targetPlan)
    {
        var currentSubscriptions = await TenantSubscriptionHelpers.GetActiveSubscriptionsForFitAsync(_unitOfWork, _tenantId);
        return await TenantSubscriptionHelpers.GetDowngradeLimitErrorAsync(
            _unitOfWork,
            _azureBlobStorageService,
            _tenantId,
            _currentTenantService.CurrentTenantContainerName,
            currentSubscriptions,
            targetPlan);
    }

    // Upgrades the subscription plan for a tenant. If no subscription exists, creates a new one.
    public async Task<ServiceResponse<TenantSubscriptionDto>> UpgradeSubscriptionPlanAsync(TenantSubscriptionPurchaseDto tenantSubscriptionPurchaseDto)
    {
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to upgrade tenant subscription. Please try again later.",
        };

        try
        {

            // Retrieve the selected subscription plan
            var subscriptionPlan = await _unitOfWork.SubscriptionPlanRepo
                .GetByConditionAsync(w => w.Id == tenantSubscriptionPurchaseDto.PlanId)
                .SingleOrDefaultAsync();

            if (subscriptionPlan == null)
            {
                _logger.LogWarning("Subscription plan not found for PlanId: {PlanId}.", tenantSubscriptionPurchaseDto.PlanId);
                serviceResponse.Message = "Subscription plan not found.";
                return serviceResponse;
            }

            // Sanitize input data
            tenantSubscriptionPurchaseDto = TrimDtoStringPropsUtil.TrimDtoStringProps(tenantSubscriptionPurchaseDto);

            var currentUser = await _unitOfWork.AccountUserRepo.GetByConditionAsync(w => w.Id == _userId).FirstOrDefaultAsync();

            var deferredProfileError = await GetDeferredProfileErrorAsync(tenantSubscriptionPurchaseDto, subscriptionPlan, currentUser);
            if (deferredProfileError != null)
            {
                serviceResponse.Message = deferredProfileError;
                return serviceResponse;
            }

            TenantSubscription tenantSubscription = null!;
            TenantSubscription? unchangedSubscription = null;
            var subscriptionSaved = false;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync(TenantSubscriptionHelpers.TenantPlanLockKey(_tenantId));

                // Fetch existing tenant subscription (if any), including plan and creator information
                var exitingtSubscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w =>
                        w.IsActive &&
                        w.TenantId == _tenantId
                    )
                    .Include(i => i.Plan)
                    .Include(i => i.CreatedByUser)
                    .SingleOrDefaultAsync();

                if (exitingtSubscription != null && exitingtSubscription.PlanId == tenantSubscriptionPurchaseDto.PlanId)
                {
                    unchangedSubscription = exitingtSubscription;
                    return;
                }

                var downgradeLimitError = await GetDowngradeLimitErrorAsync(subscriptionPlan);
                if (downgradeLimitError != null)
                {
                    serviceResponse.Message = downgradeLimitError;
                    serviceResponse.StatusCode = 400;
                    return;
                }

                // Fetch existing tenant subscription (if any), including plan and creator information
                tenantSubscription = (await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w =>
                        w.TenantId == _tenantId &&
                        w.PlanId == tenantSubscriptionPurchaseDto.PlanId &&
                        w.Status == SubscriptionStatusTypesEnum.Initiated
                    )
                    .Include(i => i.Plan)
                    .Include(i => i.CreatedByUser)
                    .FirstOrDefaultAsync())!;

                if (tenantSubscription == null || tenantSubscription.CreatedOn.Date != DateTimeOffset.UtcNow.Date)
                {
                    // No existing subscription — create new
                    tenantSubscription = tenantSubscriptionPurchaseDto.Adapt<TenantSubscription>();
                    tenantSubscription.Id = Guid.NewGuid();
                    tenantSubscription.PlanId = subscriptionPlan.Id;
                    tenantSubscription.TenantId = _tenantId;
                    tenantSubscription.RazorpaySubscriptionId = exitingtSubscription?.RazorpaySubscriptionId;
                    tenantSubscription.IsActive = subscriptionPlan.Type == SubscriptionPlanTypeEnum.Starter ? true : false;
                    tenantSubscription.Status = subscriptionPlan.Type == SubscriptionPlanTypeEnum.Starter ? SubscriptionStatusTypesEnum.Active : SubscriptionStatusTypesEnum.Initiated;
                    tenantSubscription.NextBillingDate = DateTime.UtcNow.Date;
                    tenantSubscription.IsRecurringPayment = tenantSubscriptionPurchaseDto.IsRecurringPayment;
                    tenantSubscription.CreatedByUserId = _userId;
                    tenantSubscription.LastModifiedByUserId = _userId;
                    tenantSubscription.MaxCredits = subscriptionPlan.MaxCredits;
                    tenantSubscription.MaxPublishedItems = 0;
                    tenantSubscription.MaxSpaces = subscriptionPlan.MaxSpaces;
                    tenantSubscription.MaxUsers = subscriptionPlan.MaxUsers;
                    tenantSubscription.StorageLimitMB = subscriptionPlan.StorageLimitMB;
                    tenantSubscription.HistoryRetentionDays = subscriptionPlan.HistoryRetentionDays;

                    if (tenantSubscription.IsActive)
                    {
                        await TenantSubscriptionHelpers.DeactivateActiveSubscriptionsAsync(_unitOfWork, _tenantId, tenantSubscription.Id, _userId);
                    }

                    await _unitOfWork.TenantSubscriptionRepo.InsertAsync(tenantSubscription);
                    if (!await _unitOfWork.SaveAsync())
                    {
                        _logger.LogError("Failed to create tenant subscription. TenantId: {TenantId}, PlanId: {PlanId}", _tenantId, tenantSubscriptionPurchaseDto.PlanId);
                        return;
                    }
                }
                else
                {
                    if (tenantSubscription.IsActive)
                    {
                        await TenantSubscriptionHelpers.DeactivateActiveSubscriptionsAsync(_unitOfWork, _tenantId, tenantSubscription.Id, _userId);
                    }

                    if (!await _unitOfWork.SaveAsync(checkHasChanges: true))
                    {
                        _logger.LogError("Failed to persist the billing contact for TenantId: {TenantId}.", _tenantId);
                        return;
                    }
                }

                subscriptionSaved = true;
            });
            if (unchangedSubscription != null)
            {
                serviceResponse.Data = unchangedSubscription.Adapt<TenantSubscriptionDto>();
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "No changes required. The subscription plan is already up to date.";
                return serviceResponse;
            }
            if (!subscriptionSaved) return serviceResponse;

            var (billingDetailSaved, nameChanged) = await EnsureBillingDetailAsync(
                tenantSubscription, tenantSubscriptionPurchaseDto, currentUser);
            if (!billingDetailSaved)
            {
                return serviceResponse;
            }

            if (nameChanged && currentUser != null)
                await SyncUserNameToOtherDbsAsync(currentUser);

            string? razorpayOrderId = null;

            // Only create a Razorpay subscription if it doesn't already exist and the plan is not 'Starter'
            if (subscriptionPlan.Type != SubscriptionPlanTypeEnum.Starter)
            {
                // Fetch the tenant details from the database using the Tenant ID
                var tenant = await _unitOfWork.TenantRepo.GetByConditionAsync(w => w.Id == _tenantId).FirstAsync();

                // Create a new Top-up order (non-recurring payment) using the top-up service
                var subscriptionOrder = await _topUpService.CreateTopUpAsync(new RazorpayOrderRequestDto()
                {
                    Amount = subscriptionPlan.Price,
                    Currency = subscriptionPlan.Currency,
                    Credits = 0,
                    IncludeTax = true,
                    Type = CreditTypesEnum.Subscription,
                    SubscriptionId = tenantSubscription.Id
                });

                // Check if the subscription order creation was successful
                if (subscriptionOrder?.Data != null || subscriptionOrder.StatusCode == 200)
                {
                    razorpayOrderId = subscriptionOrder.Data.RazorpayId;
                    _logger.LogInformation("Razorpay subscription created successfully for Tenant {TenantId}. Razorpay Order ID: {RazorpayOrderId}",
                                           tenant.Id, razorpayOrderId);
                }
                else
                {
                    _logger.LogWarning("Failed to update Razorpay subscription for Tenant {TenantId}. Reason: {Message}",
                                       tenantSubscription.TenantId, subscriptionOrder?.Message ?? "Unknown error");
                    serviceResponse.Message = subscriptionOrder.Message;
                    return serviceResponse;
                }
            }
            else
            {
                // Create and assign initial credits for the tenant based on the subscription
                var tenantCredit = new TenantCredit()
                {
                    CreditedOn = DateTimeOffset.UtcNow,
                    ExpiredOn = DateTime.UtcNow.Date.AddMonths(1),
                    SubscriptionId = tenantSubscription.Id,
                    AvailableCredits = subscriptionPlan.MaxCredits,
                    TenantId = _tenantId,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId
                };

                // Save tenant credit to the database
                await _unitOfWork.TenantCreditRepo.InsertAsync(tenantCredit);

                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Unable to persist tenant credit. TenantId: {TenantId}, TenantCreditId: {TenantCreditId}", _tenantId, tenantCredit.Id);
                    return serviceResponse;
                }

            }

            // Map the tenant subscription entity to a DTO for response
            var tenantSubscriptionDto = tenantSubscription.Adapt<TenantSubscriptionDto>();
            tenantSubscriptionDto.RazorpayOrderId = razorpayOrderId;

            // Set the service response with the DTO and success metadata
            serviceResponse.Data = tenantSubscriptionDto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant subscription upgraded successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while upgrading the subscription. TenantId: {TenantId}, PlanId: {PlanId}", _tenantId, tenantSubscriptionPurchaseDto.PlanId);
        }

        return serviceResponse;
    }

    // Upgrades the subscription plan for a self-hosted tenant. If no existing active subscription is found, a new subscription is created.
    public async Task<ServiceResponse<TenantSubscriptionDto>> UpgradeSelfHostedSubscriptionPlanAsync(SelfHostedSubscriptionUpgradeDto selfHostedSubscriptionUpgradeDto)
    {
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to upgrade tenant subscription. Please try again later.",
        };

        try
        {

            // Retrieve the subscription plan the tenant wants to upgrade to
            var subscriptionPlan = await _unitOfWork.SubscriptionPlanRepo
                .GetByConditionAsync(w => w.Id == selfHostedSubscriptionUpgradeDto.PlanId)
                .SingleOrDefaultAsync();

            if (subscriptionPlan == null)
            {
                _logger.LogWarning("No subscription plan found with PlanId: {PlanId}.", selfHostedSubscriptionUpgradeDto.PlanId);
                serviceResponse.Message = "Subscription plan not found.";
                return serviceResponse;
            }

            // Sanitize input data
            selfHostedSubscriptionUpgradeDto = TrimDtoStringPropsUtil.TrimDtoStringProps(selfHostedSubscriptionUpgradeDto);

            // Try to fetch the existing active tenant subscription (if any)
            var tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w =>
                    w.IsActive && w.TenantId == _tenantId
                )
                .Include(i => i.Plan)
                .SingleOrDefaultAsync();

            var tenant = await _unitOfWork.TenantRepo.GetByConditionAsync(w => w.Id == _tenantId).FirstOrDefaultAsync();

            // Log and handle failure if email verification fails
            if (!await _emailService.SendEmailUsingTemplate(
                EmailTypesEnum.SubscriptionPlanUpgrade,
                _environmentConfig.SalesEmails,
                new Dictionary<string, string>()
                {
                {"{{TenantName}}", tenant.Name },
                {"{{Email}}", _username },
                {"{{CurrentPlan}}", tenantSubscription?.Plan?.Type.ToString() ?? "None" },
                {"{{RequestedPlan}}", "Self-Hosted" },
                {"{{RequestedOn}}", DateTimeOffset.UtcNow.Date.ToString("MMMM d, yyyy") }
                }))
            {
                _logger.LogError("Failed to send email for subscription upgrade request to {SalesEmails}. Request type: {EmailType}.", _environmentConfig.SalesEmails, EmailTypesEnum.ContactUsRequest);
                return serviceResponse;
            }

            // Map the tenant subscription entity to a DTO for response
            var tenantSubscriptionDto = tenantSubscription?.Adapt<TenantSubscriptionDto>();

            // Set the successful service response with the DTO
            serviceResponse.Data = tenantSubscriptionDto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant subscription upgraded successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while upgrading subscription for TenantId: {TenantId}, PlanId: {PlanId}", _tenantId, selfHostedSubscriptionUpgradeDto.PlanId);
        }

        return serviceResponse;
    }

    // Cancels the subscription plan for a tenant. If no active subscription exists, the cancellation is skipped.
    public async Task<ServiceResponse<TenantSubscriptionDto>> CancelSubscriptionAsync(SubscriptionUpdateRequestDto subscriptionUpdateRequestDto)
    {
        // Initialize the service response with a default failure message
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to cancel tenant subscription. Please try again later.",
        };

        try
        {
            ServiceResponse<TenantSubscriptionDto>? transactionResponse = null;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"tenant-billing:{_tenantId}");

                // Fetch the existing tenant subscription to be canceled
                var tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w =>
                        w.Id == subscriptionUpdateRequestDto.SubscriptionId &&
                        w.TenantId == _tenantId &&
                        w.IsActive)
                    .SingleOrDefaultAsync();

                // If no active subscription is found, return an appropriate message
                if (tenantSubscription == null)
                {
                    _logger.LogWarning("No active subscription found for TenantId: {TenantId}, SubscriptionId: {SubscriptionId}.", _tenantId, subscriptionUpdateRequestDto.SubscriptionId);
                    transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("No active subscription found to cancel.", 400);
                    return;
                }

                // Deactivate the subscription (mark it as inactive)
                tenantSubscription.IsActive = false;
                tenantSubscription.PendingPlanId = null;
                tenantSubscription.PendingFrequency = null;
                tenantSubscription.LastModifiedByUserId = _userId;

                _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);

                // Save changes to the database
                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Failed to deactivate tenant subscription. TenantId: {TenantId}, SubscriptionId: {SubscriptionId}", _tenantId, subscriptionUpdateRequestDto.SubscriptionId);
                    return;
                }

                _logger.LogInformation("Tenant subscription deactivated. TenantId: {TenantId}, SubscriptionId: {SubscriptionId}", _tenantId, subscriptionUpdateRequestDto.SubscriptionId);

                // Map the tenant subscription entity to a DTO for response (so client gets details of canceled subscription)
                var tenantSubscriptionDto = tenantSubscription.Adapt<TenantSubscriptionDto>();

                // Set the service response with the DTO and success metadata
                transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("Tenant subscription cancelled successfully.", 200, tenantSubscriptionDto);
            });
            if (transactionResponse != null)
            {
                serviceResponse = transactionResponse;
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while cancelling the subscription. TenantId: {TenantId}, SubscriptionId: {SubscriptionId}", _tenantId, subscriptionUpdateRequestDto.SubscriptionId);
        }

        // Return the service response (either success or failure)
        return serviceResponse;
    }

    public async Task<ServiceResponse<TenantSubscriptionDto>> UpdateSubscriptionAsync(SubscriptionUpdateRequestDto subscriptionUpdateRequestDto)
    {
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to schedule tenant subscription frequency change. Please try again later.",
        };

        try
        {
            if (subscriptionUpdateRequestDto.PlanId == Guid.Empty)
            {
                return serviceResponse.Update("Invalid PlanId provided. Please provide a valid PlanId.", 400);
            }

            // IMPORTANT NOTE: frequency changes and subscription order creation serialize on the tenant billing lock.
            ServiceResponse<TenantSubscriptionDto>? transactionResponse = null;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"tenant-billing:{_tenantId}");

                var tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w =>
                        w.Id == subscriptionUpdateRequestDto.SubscriptionId &&
                        w.TenantId == _tenantId &&
                        w.IsActive)
                    .Include(i => i.Plan)
                    .SingleOrDefaultAsync();

                if (tenantSubscription == null)
                {
                    transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("No active subscription found to update.", 400);
                    return;
                }

                var currentPlan = tenantSubscription.Plan;
                if (currentPlan == null || currentPlan.Type != SubscriptionPlanTypeEnum.Pro)
                {
                    transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("Billing frequency changes are available for Pro plans only.", 400);
                    return;
                }

                var subscriptionPlan = await _unitOfWork.SubscriptionPlanRepo
                    .GetByConditionAsync(w => w.Id == subscriptionUpdateRequestDto.PlanId)
                    .SingleOrDefaultAsync();

                if (subscriptionPlan == null ||
                    subscriptionPlan.Type != currentPlan.Type ||
                    subscriptionPlan.Type != SubscriptionPlanTypeEnum.Pro ||
                    subscriptionPlan.Frequency != subscriptionUpdateRequestDto.Frequency ||
                    subscriptionPlan.Frequency == tenantSubscription.Frequency ||
                    subscriptionPlan.Currency != currentPlan.Currency ||
                    subscriptionPlan.IsDisabled ||
                    subscriptionPlan.Status != PlanStatusTypesEnum.Current)
                {
                    transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("The requested plan must be the current Pro plan in the opposite frequency and same currency.", 400);
                    return;
                }

                var downgradeLimitError = await GetDowngradeLimitErrorAsync(subscriptionPlan);
                if (downgradeLimitError != null)
                {
                    transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create(downgradeLimitError, 400);
                    return;
                }

                if (await HasPendingSubscriptionPaymentAsync())
                {
                    transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("You have a pending subscription payment. Complete it or wait for it to expire before changing your billing frequency.", 409);
                    return;
                }

                tenantSubscription.PendingPlanId = subscriptionPlan.Id;
                tenantSubscription.PendingFrequency = subscriptionPlan.Frequency;
                tenantSubscription.LastModifiedByUserId = _userId;

                _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);

                if (!await _unitOfWork.SaveAsync())
                {
                    return;
                }

                transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("Billing frequency change scheduled.", 200, tenantSubscription.Adapt<TenantSubscriptionDto>());
            });
            if (transactionResponse != null)
            {
                serviceResponse = transactionResponse;
            }
        }
        catch (DbUpdateConcurrencyException)
        {
            return serviceResponse.Update("The subscription changed while scheduling the frequency change. Refresh and try again.", 409);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while scheduling the subscription frequency change. TenantId: {TenantId}, SubscriptionId: {SubscriptionId}", _tenantId, subscriptionUpdateRequestDto.SubscriptionId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<TenantSubscriptionDto>> CancelFrequencyChangeAsync(SubscriptionUpdateRequestDto subscriptionUpdateRequestDto)
    {
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to cancel the scheduled frequency change. Please try again later.",
        };

        try
        {
            ServiceResponse<TenantSubscriptionDto>? transactionResponse = null;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"tenant-billing:{_tenantId}");

                var tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w =>
                        w.Id == subscriptionUpdateRequestDto.SubscriptionId &&
                        w.TenantId == _tenantId &&
                        w.IsActive)
                    .SingleOrDefaultAsync();

                if (tenantSubscription == null)
                {
                    transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("No active subscription found to cancel the scheduled frequency change.", 400);
                    return;
                }

                if (tenantSubscription.PendingPlanId == null && tenantSubscription.PendingFrequency == null)
                {
                    transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("No scheduled frequency change to cancel.", 400);
                    return;
                }

                if (await HasPendingSubscriptionPaymentAsync())
                {
                    transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("You have a pending subscription payment. Complete it or wait for it to expire before cancelling the scheduled frequency change.", 409);
                    return;
                }

                tenantSubscription.PendingPlanId = null;
                tenantSubscription.PendingFrequency = null;
                tenantSubscription.LastModifiedByUserId = _userId;

                _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);

                if (!await _unitOfWork.SaveAsync())
                {
                    return;
                }

                transactionResponse = ServiceResponse<TenantSubscriptionDto>.Create("Scheduled frequency change cancelled.", 200, tenantSubscription.Adapt<TenantSubscriptionDto>());
            });
            if (transactionResponse != null)
            {
                serviceResponse = transactionResponse;
            }
        }
        catch (DbUpdateConcurrencyException)
        {
            return serviceResponse.Update("The subscription changed while cancelling the scheduled frequency change. Refresh and try again.", 409);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while cancelling the scheduled frequency change. TenantId: {TenantId}, SubscriptionId: {SubscriptionId}", _tenantId, subscriptionUpdateRequestDto.SubscriptionId);
        }

        return serviceResponse;
    }

    // Cancels the recurring payment for a tenant, keeping the subscription active but stopping future payments.
    public async Task<ServiceResponse<TenantSubscriptionDto>> CancelRecurringPaymentAsync(SubscriptionUpdateRequestDto subscriptionUpdateRequestDto)
    {
        // Initialize the service response with a default failure message
        var serviceResponse = new ServiceResponse<TenantSubscriptionDto>
        {
            Data = null,
            Message = "Failed to cancel recurring payment. Please try again later.",
        };

        try
        {

            // Fetch the active tenant subscription
            var tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w => w.Id == subscriptionUpdateRequestDto.SubscriptionId && w.IsActive)
                .SingleOrDefaultAsync();

            // If no active subscription is found, return an appropriate message
            if (tenantSubscription == null)
            {
                _logger.LogWarning("No active subscription found for TenantId: {TenantId}, SubscriptionId: {SubscriptionId}.", _tenantId, subscriptionUpdateRequestDto.SubscriptionId);
                serviceResponse.Message = "No active subscription found to cancel recurring payment.";
                return serviceResponse;
            }

            // Update the tenant subscription with the new status
            _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);

            // Save changes to the database
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to update tenant subscription after canceling recurring payment. TenantId: {TenantId}, SubscriptionId: {SubscriptionId}", _tenantId, subscriptionUpdateRequestDto.SubscriptionId);
                return serviceResponse;
            }


            // Map the tenant subscription entity to a DTO for response (so client gets details of canceled payment)
            var tenantSubscriptionDto = tenantSubscription.Adapt<TenantSubscriptionDto>();

            // Set the service response with the DTO and success metadata
            serviceResponse.Data = tenantSubscriptionDto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Recurring payment canceled successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while canceling the recurring payment. TenantId: {TenantId}, SubscriptionId: {SubscriptionId}", _tenantId, subscriptionUpdateRequestDto.SubscriptionId);
        }

        // Return the service response (either success or failure)
        return serviceResponse;
    }

    public async Task<ServiceResponse<List<TenantSubscriptionInfoDto>>> GetAllSubscriptionsAsync()
    {
        // Initialize ServiceResponse with a default failed response
        var serviceResponse = new ServiceResponse<List<TenantSubscriptionInfoDto>>
        {
            Data = new List<TenantSubscriptionInfoDto>(),
            StatusCode = 200,
            Message = "Tenant subscriptions retrieved successfully."
        };

        try
        {

            // Fetch all active subscriptions with their history retention details
            var subscriptions = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w => w.IsActive)
                .ToListAsync();


            // Check if any subscriptions are retrieved
            if (subscriptions.Any())
            {
                serviceResponse.Data = subscriptions.Select(s => new TenantSubscriptionInfoDto
                {
                    SubscriptionId = s.Id,
                    TenantId = s.TenantId,
                    // IMPORTANT NOTE: the cleanup feed reports the stored value, not the Community cap,
                    // so a paid database booted as Community cannot purge history above what it stored.
                    HistoryRetentionDays = HistoryRetentionUtil.GetStoredRetentionDays(s.HistoryRetentionDays)
                }).ToList();
            }
            else
            {
                // If no subscriptions found, return an empty list
                serviceResponse.Data = new List<TenantSubscriptionInfoDto>();
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while retrieving subscriptions.");
        }

        return serviceResponse;
    }
}