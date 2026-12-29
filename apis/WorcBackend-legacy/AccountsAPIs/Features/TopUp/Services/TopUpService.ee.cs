namespace AccountsAPIs.Services
{
    public class TopUpService : ITopUpService
    {
        private readonly IUnitOfWork _unitOfWork;
        private readonly Razorpay.Api.RazorpayClient _razorpayClient;
        private readonly ILogger<TopUpService> _logger;
        private readonly IOrderService _orderService;
        private readonly Guid _userId;
        private readonly Guid _tenantId;

        public TopUpService(
            IUnitOfWork unitOfWork,
            ILogger<TopUpService> logger,
            IHttpContextAccessor httpContextAccessor,
            Razorpay.Api.RazorpayClient razorpayClient,
            IOrderService orderService
            )
        {
            _unitOfWork = unitOfWork;
            _logger = logger;
            _razorpayClient = razorpayClient;
            _orderService = orderService;

            // Extract user ID from JWT token claims for audit purposes (Logging user actions)
            _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());

            // Extract tenant ID from JWT token claims to tie actions to the correct tenant
            _tenantId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("tntid") ?? Guid.Empty.ToString());
        }

        // Initiates a new top-up transaction based on the provided top-up details.
        public async Task<ServiceResponse<RazorpayOrderRequestDto>> CreateTopUpAsync(RazorpayOrderRequestDto razorpayOrderRequestDto)
        {
            // Initialize service response with default failure message
            var serviceResponse = new ServiceResponse<RazorpayOrderRequestDto>
            {
                Data = null,
                Message = "Failed to create the top-up request. Please try again."
            };

            try
            {
                // Clean up string properties to remove unwanted leading/trailing spaces
                razorpayOrderRequestDto = TrimDtoStringPropsUtil.TrimDtoStringProps(razorpayOrderRequestDto);

                serviceResponse = razorpayOrderRequestDto.Type == CreditTypesEnum.Subscription
                    ? await ProcessSubscriptionTopUpAsync(razorpayOrderRequestDto)
                    : await ProcessTopUpAsync(razorpayOrderRequestDto);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "An error occurred while processing top-up transaction. Amount: {Amount}, Currency: {Currency}",
                                 razorpayOrderRequestDto.Amount, razorpayOrderRequestDto.Currency);
            }

            // Return the service response (success or failure)
            return serviceResponse;
        }

        private async Task<ServiceResponse<RazorpayOrderRequestDto>> ProcessSubscriptionTopUpAsync(RazorpayOrderRequestDto razorpayOrderRequestDto)
        {
            var serviceResponse = new ServiceResponse<RazorpayOrderRequestDto>
            {
                Data = null,
                Message = "Failed to create the top-up request. Please try again."
            };

            if (razorpayOrderRequestDto.SubscriptionId == null || razorpayOrderRequestDto.SubscriptionId == Guid.Empty)
            {
                serviceResponse.Message = "Subscription is required for subscription payments.";
                return serviceResponse;
            }

            ServiceResponse<RazorpayOrderRequestDto>? preparationError = null;
            BillingHistory? reservationEntity = null;
            OrderRequestDto? orderRequest = null;

            // IMPORTANT NOTE: subscription pricing reads the pending frequency change and inserts
            // the pending billing row under the tenant lock; the Razorpay HTTP call runs after commit.
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"tenant-billing:{_tenantId}");

                var tenant = await _unitOfWork.TenantRepo.GetByConditionAsync(w => w.Id == _tenantId).FirstOrDefaultAsync();
                if (tenant == null)
                {
                    preparationError = ServiceResponse<RazorpayOrderRequestDto>.Create("Tenant not found", 400);
                    return;
                }

                var subscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w =>
                        w.Id == razorpayOrderRequestDto.SubscriptionId.Value &&
                        w.TenantId == _tenantId &&
                        (w.IsActive || w.Status == SubscriptionStatusTypesEnum.Initiated))
                    .FirstOrDefaultAsync();

                if (subscription == null)
                {
                    preparationError = ServiceResponse<RazorpayOrderRequestDto>.Create("Subscription not found.", 400);
                    return;
                }

                var effectivePlanId = subscription.IsActive && subscription.PendingPlanId.HasValue
                    ? subscription.PendingPlanId.Value
                    : subscription.PlanId;

                var effectivePlan = await _unitOfWork.SubscriptionPlanRepo
                    .GetByConditionAsync(w => w.Id == effectivePlanId)
                    .FirstOrDefaultAsync();

                if (effectivePlan == null)
                {
                    preparationError = ServiceResponse<RazorpayOrderRequestDto>.Create("Subscription plan not found.", 400);
                    return;
                }

                var amount = effectivePlan.Price;
                if (tenant.Country == CountriesEnum.India)
                {
                    // Apply a default tax rate of 18% (represented as 1.18) for subscriptions in India
                    amount = Math.Round(amount * 1.18m, 2);
                }

                var existingBilling = await _unitOfWork.BillingDetailRepo
                    .GetByConditionAsync(w => w.TenantId == _tenantId)
                    .OrderByDescending(o => o.CreatedOn)
                    .FirstOrDefaultAsync();

                if (existingBilling == null)
                {
                    _logger.LogError("No existing billing details found for tenant: {TenantId}", _tenantId);
                    preparationError = ServiceResponse<RazorpayOrderRequestDto>.Create("No existing billing details found for the tenant.", 400);
                    return;
                }

                var reservation = new BillingHistory
                {
                    Id = Guid.NewGuid(),
                    TenantId = _tenantId,
                    BillingDetailId = existingBilling.Id,
                    Currency = effectivePlan.Currency,
                    Amount = amount,
                    PricedPlanId = effectivePlan.Id,
                    PricedAmount = amount,
                    PricedCurrency = effectivePlan.Currency,
                    Type = CreditTypesEnum.Subscription,
                    Quantity = razorpayOrderRequestDto.Credits,
                    PaymentStatus = PaymentStatusTypesEnum.Created,
                    SubscriptionId = razorpayOrderRequestDto.SubscriptionId,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId,
                };

                await _unitOfWork.BillingHistoryRepo.InsertAsync(reservation);
                if (!await _unitOfWork.SaveAsync())
                {
                    throw new InvalidOperationException("Failed to save the subscription order reservation.");
                }

                reservationEntity = reservation;
                orderRequest = new OrderRequestDto
                {
                    Amount = amount,
                    Currency = effectivePlan.Currency,
                    Receipt = $"{razorpayOrderRequestDto.Credits}"
                };
            });

            if (preparationError != null)
                return preparationError;
            if (orderRequest == null || reservationEntity == null)
                return serviceResponse;

            var orderResponse = await _orderService.CreateOrderAsync(orderRequest);
            if (orderResponse.Data == null || orderResponse.StatusCode != 200)
            {
                _logger.LogError("Order creation failed. Amount: {Amount}, Currency: {Currency}, Credits: {Credits}, StatusCode: {StatusCode}, Message: {Message}",
                                 orderRequest.Amount, orderRequest.Currency, razorpayOrderRequestDto.Credits, orderResponse.StatusCode, orderResponse.Message);

                try
                {
                    await _unitOfWork.ExecuteInTransactionAsync(async () =>
                    {
                        await _unitOfWork.AcquireAdvisoryLockAsync($"tenant-billing:{_tenantId}");

                        _unitOfWork.BillingHistoryRepo.Delete(reservationEntity);
                        if (!await _unitOfWork.SaveAsync())
                        {
                            throw new InvalidOperationException("Failed to delete the subscription order reservation.");
                        }
                    });
                }
                catch (Exception cleanupEx)
                {
                    _logger.LogError(cleanupEx, "Failed to remove the subscription order reservation after Razorpay order creation failed.");
                }

                serviceResponse.Message = $"Order creation failed: {orderResponse.Message ?? "Please try again."}";
                return serviceResponse;
            }

            var razorpayOrderId = orderResponse.Data.Id;
            try
            {
                await _unitOfWork.ExecuteInTransactionAsync(async () =>
                {
                    await _unitOfWork.AcquireAdvisoryLockAsync($"tenant-billing:{_tenantId}");
                    reservationEntity.RazorpayOrderId = razorpayOrderId;
                    reservationEntity.LastModifiedByUserId = _userId;
                    _unitOfWork.BillingHistoryRepo.Update(reservationEntity);
                    if (!await _unitOfWork.SaveAsync())
                    {
                        throw new InvalidOperationException("Failed to attach the Razorpay order ID to the subscription order reservation.");
                    }
                });
            }
            catch (Exception attachEx)
            {
                _logger.LogError(attachEx, "Failed to attach Razorpay Order ID {RazorpayOrderId} to subscription order reservation {ReservationId}.", razorpayOrderId, reservationEntity.Id);

                try
                {
                    await _unitOfWork.ExecuteInTransactionAsync(async () =>
                    {
                        await _unitOfWork.AcquireAdvisoryLockAsync($"tenant-billing:{_tenantId}");
                        _unitOfWork.BillingHistoryRepo.Detach(reservationEntity);
                        var reservationToDelete = await _unitOfWork.BillingHistoryRepo
                            .GetByConditionAsync(w => w.Id == reservationEntity.Id)
                            .FirstOrDefaultAsync();
                        if (reservationToDelete == null)
                            return;

                        _unitOfWork.BillingHistoryRepo.Delete(reservationToDelete);
                        if (!await _unitOfWork.SaveAsync())
                        {
                            throw new InvalidOperationException("Failed to delete the subscription order reservation after attach failure.");
                        }
                    });
                }
                catch (Exception cleanupEx)
                {
                    _logger.LogError(cleanupEx, "Failed to remove subscription order reservation {ReservationId} after Razorpay Order ID {RazorpayOrderId} attach failure.", reservationEntity.Id, razorpayOrderId);
                }

                throw;
            }

            razorpayOrderRequestDto.Amount = orderRequest.Amount;
            razorpayOrderRequestDto.Currency = orderRequest.Currency;
            razorpayOrderRequestDto.RazorpayId = razorpayOrderId;
            serviceResponse.Data = razorpayOrderRequestDto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Top-up request successfully processed.";
            _logger.LogInformation("Top-up request successfully processed. Razorpay Order ID: {RazorpayOrderId}, Amount: {Amount}",
                                   razorpayOrderId.Replace("\r", " ").Replace("\n", " "),
                                   orderRequest.Amount.ToString().Replace("\r", " ").Replace("\n", " "));
            return serviceResponse;
        }

        private async Task<ServiceResponse<RazorpayOrderRequestDto>> ProcessTopUpAsync(RazorpayOrderRequestDto razorpayOrderRequestDto)
        {
            // Initialize service response with default failure message
            var serviceResponse = new ServiceResponse<RazorpayOrderRequestDto>
            {
                Data = null,
                Message = "Failed to create the top-up request. Please try again."
            };

            // Fetch tenant information based on tenant ID
            var tenant = await _unitOfWork.TenantRepo.GetByConditionAsync(w => w.Id == _tenantId).FirstOrDefaultAsync();

            // Check if the tenant was found
            if (tenant == null)
            {
                // Return an error message if the tenant is not found
                serviceResponse.Message = "Tenant not found";
                return serviceResponse;
            }


            // Retrieve the tenant's subscription based on the provided tenant ID and ensure the subscription is active.
            var tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w =>
                    w.TenantId == tenant.Id &&
                    w.IsActive
                )
                .AsNoTracking()
                .SingleOrDefaultAsync();

            // Check if the subscription is either not found or the next billing date is in the past.
            if (razorpayOrderRequestDto.Type == CreditTypesEnum.TopUp && (tenantSubscription == null || tenantSubscription.NextBillingDate.Date < DateTimeOffset.UtcNow.Date))
            {
                _logger.LogWarning("Subscription not found or next billing date has passed for SubscriptionId: {SubscriptionId}",
                                   (razorpayOrderRequestDto.SubscriptionId?.ToString() ?? string.Empty).Replace("\r", " ").Replace("\n", " "));
                serviceResponse.Message = "Your subscription has expired. Please renew it before attempting to top up.";
                return serviceResponse;
            }

            razorpayOrderRequestDto.SubscriptionId = null;

            // Prepare the order request using the provided top-up details
            var orderRequest = new OrderRequestDto
            {
                Amount = razorpayOrderRequestDto.Amount,
                Currency = razorpayOrderRequestDto.Currency,
                Receipt = $"{razorpayOrderRequestDto.Credits}"
            };

            // Call the OrderService to create an order on Razorpay
            var orderResponse = await _orderService.CreateOrderAsync(orderRequest);

            // If order creation fails, log failure details and return an error response
            if (orderResponse.Data == null || orderResponse.StatusCode != 200)
            {
                _logger.LogError("Order creation failed. Amount: {Amount}, Currency: {Currency}, Credits: {Credits}, StatusCode: {StatusCode}, Message: {Message}",
                                 razorpayOrderRequestDto.Amount, razorpayOrderRequestDto.Currency, razorpayOrderRequestDto.Credits, orderResponse.StatusCode, orderResponse.Message);

                // Set error message in the response
                serviceResponse.Message = $"Order creation failed: {orderResponse.Message ?? "Please try again."}";
                return serviceResponse;
            }

            // Update the top-up DTO with the Razorpay Order ID
            var razorpayOrderId = orderResponse.Data.Id;
            razorpayOrderRequestDto.RazorpayId = razorpayOrderId;

            // Fetch the most recent billing details for the tenant
            var existingBilling = await _unitOfWork.BillingDetailRepo
                .GetByConditionAsync(w => w.TenantId == _tenantId)
                .OrderByDescending(o => o.CreatedOn)
                .FirstOrDefaultAsync();

            // Check if existingBilling is null
            if (existingBilling == null)
            {
                _logger.LogError("No existing billing details found for tenant: {TenantId}", _tenantId);
                serviceResponse.Message = "No existing billing details found for the tenant.";
                return serviceResponse;
            }

            // Create a new billing detail record for the top-up transaction
            var billingHistory = new BillingHistory()
            {
                TenantId = _tenantId,
                BillingDetailId = existingBilling.Id,
                Currency = razorpayOrderRequestDto.Currency,
                Amount = razorpayOrderRequestDto.Amount,
                Type = razorpayOrderRequestDto.Type,
                Quantity = razorpayOrderRequestDto.Credits,
                PaymentStatus = PaymentStatusTypesEnum.Created,
                RazorpayOrderId = razorpayOrderRequestDto.RazorpayId,
                SubscriptionId = razorpayOrderRequestDto.SubscriptionId,
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
            };

            // Insert the billing history into the database
            await _unitOfWork.BillingHistoryRepo.InsertAsync(billingHistory);

            // Commit the transaction if insertion is successful
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to save the top-up transaction for Amount: {Amount}, Currency: {Currency}", razorpayOrderRequestDto.Amount, razorpayOrderRequestDto.Currency);
                return serviceResponse;
            }

            // Set success message and response data if everything succeeds
            serviceResponse.Data = razorpayOrderRequestDto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Top-up request successfully processed.";
            _logger.LogInformation("Top-up request successfully processed. Razorpay Order ID: {RazorpayOrderId}, Amount: {Amount}",
                                   razorpayOrderId.Replace("\r", " ").Replace("\n", " "),
                                   razorpayOrderRequestDto.Amount.ToString().Replace("\r", " ").Replace("\n", " "));

            // Return the service response (success or failure)
            return serviceResponse;
        }
    }
}
