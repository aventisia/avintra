using Newtonsoft.Json.Linq;

namespace AccountsAPIs.Services;

public class WebhookService : IWebhookService
{
    private readonly IUnitOfWork _unitOfWork;
    private readonly ILogger<WebhookService> _logger;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly IEmailService _emailService;
    private readonly IAzureBlobStorageService _azureBlobStorageService;

    // Declare the constant at the class level
    private const string ACCOUNT_EMAIL = "accounts@aventisia.com";

    public WebhookService(
        IUnitOfWork unitOfWork,
        ILogger<WebhookService> logger,
        EnvironmentConfig environmentConfig,
        IEmailService emailService,
        IAzureBlobStorageService azureBlobStorageService)
    {
        _unitOfWork = unitOfWork;
        _logger = logger;
        _environmentConfig = environmentConfig;
        _emailService = emailService;
        _azureBlobStorageService = azureBlobStorageService;
    }

    public async Task<bool> HandleWebhookAsync(HttpRequest request)
    {

        try
        {
            // Read the raw body from the incoming HTTP request
            string body;
            using (var reader = new StreamReader(request.Body, Encoding.UTF8))
            {
                body = await reader.ReadToEndAsync();
            }


            // Retrieve the Razorpay signature from the headers
            string? signature = request.Headers["X-Razorpay-Signature"];
            if (string.IsNullOrEmpty(signature))
            {
                _logger.LogWarning("Missing X-Razorpay-Signature header.");
                return false;
            }

            // Fetch the webhook secret from configuration to validate the signature
            string secret = _environmentConfig.RazorpayWebhookSecret;

            // Verify the authenticity of the webhook request by comparing the Razorpay signature with a computed hash using the request body and secret.
            Razorpay.Api.Utils.verifyWebhookSignature(body, signature, secret);


            // Parse the JSON payload from the body
            var json = Newtonsoft.Json.Linq.JObject.Parse(body);

            // Extract the event type (e.g., payment.captured, order.paid, etc.)
            string eventType = json["event"]?.ToString()?.ToLower() ?? string.Empty;

            if (string.IsNullOrEmpty(eventType))
            {
                _logger.LogWarning("Event type missing in webhook payload.");
                return false;
            }


            // Pass the event to the appropriate handler for business logic processing
            await DispatchEventAsync(eventType, json);


            return true;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to handle Razorpay webhook.");
            return false;
        }
    }

    // Dispatches incoming events to their corresponding handler methods based on the event type.
    private async Task DispatchEventAsync(string eventType, Newtonsoft.Json.Linq.JObject json)
    {

        switch (eventType)
        {
            // ========================== Payment Events ==========================

            case "payment.authorized":
                await ProcessPaymentHistoryAsync(json, PaymentStatusTypesEnum.Authorized); break;

            case "payment.failed":
                // Update payment history in the database as failed
                await ProcessPaymentHistoryAsync(json, PaymentStatusTypesEnum.Failed);

                // Send payment failure notification email to the user
                await SendPaymentEmailNotificationAsync(false, json);
                break;

            case "payment.captured":
                // Update payment history in the database as successful
                await ProcessPaymentHistoryAsync(json, PaymentStatusTypesEnum.Captured);

                // Send payment success notification email to the user
                await SendPaymentEmailNotificationAsync(true, json);
                break;

            // ========================== Order Events ==========================

            case "order.paid":
                await ProcessOrderPaidAsync(json); break;

            // case "order.notification.delivered":
            //     await HandleOrderNotificationDelivered(json); break;

            // case "order.notification.failed":
            //     await HandleOrderNotificationFailed(json); break;

            // ========================== Invoice Events ==========================

            case "invoice.paid":
                await ProcessInvoicePaidAsync(json); break;

            // case "invoice.partially_paid":
            //     await HandleInvoicePartiallyPaid(json); break;

            // case "invoice.expired":
            //     await HandleInvoiceExpired(json); break;  

            // ========================== Subscription Events ==========================

            case "subscription.authenticated":
                await ProcessSubscriptionStatusUpdate(json, SubscriptionStatusTypesEnum.Authenticated);
                break;

            case "subscription.paused":
                await ProcessSubscriptionStatusUpdate(json, SubscriptionStatusTypesEnum.Paused);
                break;

            case "subscription.resumed":
                await ProcessSubscriptionStatusUpdate(json, SubscriptionStatusTypesEnum.Paused);
                break;

            case "subscription.activated":
                await ProcessSubscriptionStatusUpdate(json, SubscriptionStatusTypesEnum.Active);
                break;

            case "subscription.pending":
                await ProcessSubscriptionStatusUpdate(json, SubscriptionStatusTypesEnum.Pending);
                break;

            case "subscription.halted":
                await ProcessSubscriptionStatusUpdate(json, SubscriptionStatusTypesEnum.Halted);
                break;

            case "subscription.charged":

                // Invoke the method to handle the subscription status update to 'Active'
                TenantSubscription? tenantSubscription = await HandleActivateSubscriptionStatus(json);

                // Handle and save billing-related information from the webhook
                await ProcessBillingDetail(json, tenantSubscription);

                if (tenantSubscription == null)
                {
                    _logger.LogWarning("Skipping credit assignment because subscription.charged did not activate a subscription.");
                    break;
                }

                // Allocate credits based on the subscription details
                await AssignCreditAsync(tenantSubscription);
                break;

            case "subscription.cancelled":
                await ProcessSubscriptionStatusUpdate(json, SubscriptionStatusTypesEnum.Cancelled);
                break;

            case "subscription.completed":
                await ProcessSubscriptionStatusUpdate(json, SubscriptionStatusTypesEnum.Completed);
                break;

            case "subscription.updated":
                await ProcessSubscriptionStatusUpdate(json, SubscriptionStatusTypesEnum.Authenticated);
                break;

            // ========================== Dispute Events ==========================

            // case "payment.dispute.created":
            //     await HandlePaymentDisputeCreated(json); break;

            // case "payment.dispute.won":
            //     await HandlePaymentDisputeWon(json); break;

            // case "payment.dispute.lost":
            //     await HandlePaymentDisputeLost(json); break;

            // case "payment.dispute.closed":
            //     await HandlePaymentDisputeClosed(json); break;

            // case "payment.dispute.under_review":
            //     await HandlePaymentDisputeUnderReview(json); break;

            // case "payment.dispute.action_required":
            //     await HandlePaymentDisputeActionRequired(json); break;

            // ========================== Fund Account Validation Events ==========================

            // case "fund_account.validation.completed":
            //     await HandleFundAccountValidationCompleted(json); break;

            // case "fund_account.validation.failed":
            //     await HandleFundAccountValidationFailed(json); break;

            // ========================== Payment Downtime Events ==========================

            // case "payment.downtime.started":
            //     await HandlePaymentDowntimeStarted(json); break;

            // case "payment.downtime.updated":
            //     await HandlePaymentDowntimeUpdated(json); break;

            // case "payment.downtime.resolved":
            //     await HandlePaymentDowntimeResolved(json); break;

            // ========================== Refund Events ==========================

            // case "refund.speed_changed":
            //     await HandleRefundSpeedChanged(json); break;

            // case "refund.processed":
            //     await HandleRefundProcessed(json); break;

            // case "refund.failed":
            //     await HandleRefundFailed(json); break;

            // case "refund.created":
            //     await HandleRefundCreated(json); break;

            // ========================== Account Events ==========================

            // case "account.instantly_activated":
            //     await HandleAccountInstantlyActivated(json); break;

            // case "account.activated_kyc_pending":
            //     await HandleAccountActivatedKYCPending(json); break;

            // ========================== Payment Link Events ==========================

            // case "payment_link.paid":
            //     await HandlePaymentLinkPaid(json); break;

            // case "payment_link.partially_paid":
            //     await HandlePaymentLinkPartiallyPaid(json); break;

            // case "payment_link.expired":
            //     await HandlePaymentLinkExpired(json); break;

            // case "payment_link.cancelled":
            //     await HandlePaymentLinkCancelled(json); break;

            // ========================== Unhandled Events ==========================

            default:
                break;
        }
    }

    // Method to handle the activation of a subscription based on the webhook data.
    private async Task<TenantSubscription?> HandleActivateSubscriptionStatus(JObject json)
    {
        // Initialize the tenant subscription variable, which will hold the subscription data.
        TenantSubscription? tenantSubscription = null;

        // Extract the Razorpay subscription entity from the incoming JSON payload.
        var razorpaySubscriptionEntity = json["payload"]?["subscription"]?["entity"];

        // Extract Razorpay Subscription ID and Customer ID from the entity.
        var razorpaySubscriptionId = razorpaySubscriptionEntity?["id"]?.ToString();
        var razorpayCustomerId = razorpaySubscriptionEntity?["customer_id"]?.ToString();

        // If Razorpay Subscription ID is missing or invalid, log a warning and return early.
        if (string.IsNullOrEmpty(razorpaySubscriptionId))
        {
            _logger.LogWarning("The Razorpay Subscription ID is missing or invalid in the payload.");
            return null;
        }


        try
        {
            // Fetch the tenant associated with the Razorpay Customer ID.
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(t => t.RazorpayCustomerId == razorpayCustomerId)
                .FirstOrDefaultAsync();

            // If no tenant is found, log a warning and return.
            if (tenant == null)
            {
                _logger.LogWarning("No tenant found for Razorpay Customer ID: {RazorpayCustomerId}.", razorpayCustomerId);
                return null;
            }


            string? refusalReason = null;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync(TenantSubscriptionHelpers.TenantPlanLockKey(tenant.Id));

                // Retrieve the subscription corresponding to the Razorpay Subscription ID.
                tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(s => s.TenantId == tenant.Id && s.RazorpaySubscriptionId == razorpaySubscriptionId)
                    .Include(i => i.Plan)
                    .FirstOrDefaultAsync();

                // If no matching subscription is found, log a warning and return null.
                if (tenantSubscription == null)
                {
                    _logger.LogWarning("No matching subscription found for Razorpay Subscription ID: {RazorpaySubscriptionId}.", razorpaySubscriptionId);
                    return;
                }

                // Recheck plan fit before activating so usage that grew after checkout cannot land over-limit.
                var targetPlan = tenantSubscription.Plan;
                if (targetPlan == null)
                {
                    _logger.LogWarning("No subscription plan found for Razorpay Subscription ID: {RazorpaySubscriptionId}.", razorpaySubscriptionId);
                    tenantSubscription = null;
                    return;
                }

                // Extract subscription end date from the Razorpay subscription entity.
                DateTimeOffset? subscriptionEndDate = razorpaySubscriptionEntity["current_end"] != null
                    ? DateTimeOffset.FromUnixTimeSeconds(Convert.ToInt64(razorpaySubscriptionEntity["current_end"])).ToUniversalTime()
                    : (DateTimeOffset?)null;

                // Calculate the next billing date based on the subscription's end date, or default to the frequency (monthly or yearly).
                var nextBillingDate = subscriptionEndDate ?? (tenantSubscription.Frequency == SubscriptionFrequenciesEnum.Monthly
                    ? DateTimeOffset.UtcNow.AddMonths(1)
                    : DateTimeOffset.UtcNow.AddYears(1));

                var containerName = string.IsNullOrEmpty(tenant.ContainerName)
                    ? TenantContainerUtil.GenerateName(tenant.Name)
                    : tenant.ContainerName;

                refusalReason = await TenantSubscriptionHelpers.ActivateSubscriptionAsync(
                    _unitOfWork,
                    _azureBlobStorageService,
                    tenant.Id,
                    containerName,
                    tenantSubscription,
                    targetPlan,
                    nextBillingDate,
                    tenant.LastModifiedByUserId);

                if (refusalReason == null)
                    return;

                tenantSubscription.IsActive = false;
                tenantSubscription.Status = SubscriptionStatusTypesEnum.Cancelled;
                tenantSubscription.PendingPlanId = null;
                tenantSubscription.PendingFrequency = null;
                tenantSubscription.LastModifiedByUserId = tenant.LastModifiedByUserId;
                _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);
                await _unitOfWork.SaveAsync();
            });

            if (refusalReason != null)
            {
                _logger.LogWarning("Subscription activation refused for Razorpay Subscription ID {RazorpaySubscriptionId}: {Message}", razorpaySubscriptionId, refusalReason);
                if (tenantSubscription != null)
                {
                    var razorpayPaymentId = json["payload"]?["payment"]?["entity"]?["id"]?.ToString();
                    await SendActivationRefusalEmailAsync(
                        tenantSubscription,
                        tenantSubscription.Plan?.Name ?? tenantSubscription.PlanId.ToString(),
                        refusalReason,
                        razorpayPaymentId);
                }
                tenantSubscription = null;
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to activate subscription during webhook processing.");
            tenantSubscription = null;
        }

        // Return the updated tenant subscription, or null if no update was made.
        return tenantSubscription;
    }

    private async Task<TenantSubscription?> ProcessSubscriptionStatusUpdate(JObject json, SubscriptionStatusTypesEnum targetStatus)
    {
        // Declare a variable to hold the tenant subscription object, initialized to null.
        // This will eventually hold the subscription data retrieved from the database or remain null if no matching subscription is found.
        TenantSubscription? tenantSubscription = null;

        // Extract the Razorpay subscription entity from the incoming JSON payload.
        var razorpaySubscriptionEntity = json["payload"]?["subscription"]?["entity"];

        // Extract the Razorpay Subscription ID directly from the "entity" object.
        var razorpaySubscriptionId = razorpaySubscriptionEntity["id"]?.ToString();
        var razorpayCustomerId = razorpaySubscriptionEntity?["customer_id"]?.ToString();

        // Return early if the Razorpay Subscription ID is missing or invalid in the payload.
        if (string.IsNullOrEmpty(razorpaySubscriptionId))
        {
            _logger.LogWarning("The subscription ID is either missing or invalid in the webhook payload.");
            return tenantSubscription;
        }


        try
        {
            // Fetch the tenant associated with the Razorpay Customer ID.
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(t => t.RazorpayCustomerId == razorpayCustomerId)
                .FirstOrDefaultAsync();

            // If no tenant is found, log a warning and return.
            if (tenant == null)
            {
                _logger.LogWarning("No tenant found for Razorpay Customer ID: {RazorpayCustomerId}.", razorpayCustomerId);
                return null;
            }
            // Retrieve the active subscription from the database using the Razorpay Subscription ID.
            // The query filters for subscriptions that match the Razorpay ID and are marked as active.
            tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w => w.TenantId == tenant.Id && w.RazorpaySubscriptionId == razorpaySubscriptionId)
                .Include(i => i.Plan)
                .AsNoTracking()
                .FirstOrDefaultAsync();

            // If no active subscription is found in the database, log a warning and return early.
            if (tenantSubscription == null)
            {
                _logger.LogWarning("No active subscription found for Razorpay Subscription ID: {RazorpaySubscriptionId}.", razorpaySubscriptionId);
                return tenantSubscription;
            }

            tenantSubscription.Status = targetStatus;


            // Update the subscription entity in the repository.
            _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);

            // Attempt to persist the changes to the database.
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to save the subscription status update for Subscription ID {RazorpaySubscriptionId}.", razorpaySubscriptionId);
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to update subscription status during webhook processing.");
        }

        // Return the updated tenant subscription object (may still be null if no update was made).
        return tenantSubscription;
    }

    private async Task ProcessBillingDetail(JObject json, TenantSubscription? tenantSubscription)
    {
        // Extract the subscription ID
        var subscriptionId = json["payload"]?["subscription"]?["entity"]?["id"]?.ToString();

        if (string.IsNullOrEmpty(subscriptionId))
        {
            _logger.LogWarning("Billing detail processing skipped: Subscription ID is missing in the webhook payload.");
            return;
        }


        try
        {
            var amountPaid = json["payload"]?["payment"]?["entity"]?["amount"]?.ToObject<int?>();

            // Extract the 'payment' entity as a JObject
            var paymentEntity = json["payload"]?["payment"]?["entity"] as JObject;

            // Optional: Extract invoice/charge/payment-related details
            if (tenantSubscription == null)
            {
                // Retrieve the corresponding subscription
                tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                    .GetByConditionAsync(w => w.RazorpaySubscriptionId == subscriptionId)
                    .Include(i => i.Plan)
                    .FirstOrDefaultAsync();
            }

            if (tenantSubscription == null)
            {
                _logger.LogWarning("Billing detail processing failed: Subscription with ID {SubscriptionId} not found.", subscriptionId);
                return;
            }

            // Get the most recent billing detail with valid contact and address
            var lastBillingDetail = await _unitOfWork.BillingDetailRepo
                .GetByConditionAsync(w => w.TenantId == tenantSubscription.TenantId)
                .OrderByDescending(o => o.CreatedOn)
                .FirstOrDefaultAsync();

            if (lastBillingDetail == null)
            {
                _logger.LogWarning("Billing detail processing failed: No billing detail found for TenantId {TenantId}.", tenantSubscription.TenantId);
                return;
            }

            // Extract Razorpay Payment ID from payment entity
            var razorpayPaymentId = paymentEntity["id"]?.ToString();

            // Check if a billing record already exists for this Razorpay payment and subscription
            var existingBillingHistory = await _unitOfWork.BillingHistoryRepo
                .GetByConditionAsync(w =>
                    w.TenantId == tenantSubscription.TenantId &&
                    w.BillingDetailId == lastBillingDetail.Id &&
                    (w.RazorpayPaymentId == razorpayPaymentId || w.RazorpayPaymentId == null)
                )
                .FirstOrDefaultAsync();

            if (existingBillingHistory != null)
            {
                // Update the existing record if found
                _logger.LogInformation("Updating existing billing record for Razorpay Payment ID {RazorpayPaymentId}", paymentEntity["id"]);

                existingBillingHistory.Amount = paymentEntity["amount"]?.ToObject<int?>() / 100 ?? 0;
                existingBillingHistory.RazorpayInvoiceId = paymentEntity["invoice_id"]?.ToObject<string?>() ?? string.Empty;
                existingBillingHistory.RazorpayOrderId = paymentEntity["order_id"]?.ToObject<string?>() ?? string.Empty;
                existingBillingHistory.PaymentStatus = (PaymentStatusTypesEnum)Enum.Parse(typeof(PaymentStatusTypesEnum), paymentEntity["status"]?.ToString(), ignoreCase: true);
                existingBillingHistory.LastModifiedByUserId = tenantSubscription.CreatedByUserId;

                // Save the updated record
                _unitOfWork.BillingHistoryRepo.Update(existingBillingHistory);
            }
            else
            {
                // Create a new billing record if not found
                _logger.LogInformation("Creating new billing history record for Razorpay Payment ID {RazorpayPaymentId}", paymentEntity["id"]);

                var billingHistory = new BillingHistory
                {
                    BillingDetailId = lastBillingDetail.Id,
                    Amount = paymentEntity["amount"]?.ToObject<int?>() / 100 ?? 0,
                    RazorpayInvoiceId = paymentEntity["invoice_id"]?.ToObject<string?>() ?? string.Empty,
                    RazorpayPaymentId = paymentEntity["id"]?.ToObject<string?>() ?? string.Empty,
                    RazorpayOrderId = paymentEntity["order_id"]?.ToObject<string?>() ?? string.Empty,
                    PaymentStatus = (PaymentStatusTypesEnum)Enum.Parse(typeof(PaymentStatusTypesEnum), paymentEntity["status"]?.ToString(), ignoreCase: true),
                    Currency = (CurrencyTypesEnum)Enum.Parse(typeof(CurrencyTypesEnum), paymentEntity["currency"]?.ToString(), ignoreCase: true),
                    CreatedByUserId = tenantSubscription.CreatedByUserId,
                    LastModifiedByUserId = tenantSubscription.CreatedByUserId,
                    TenantId = tenantSubscription.TenantId
                };

                // Save the new billing record
                await _unitOfWork.BillingHistoryRepo.InsertAsync(billingHistory);
            }

            // Commit the transaction
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to save billing history record for Subscription ID {SubscriptionId}.", subscriptionId);
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Exception while processing billing details for Razorpay Subscription ID {SubscriptionId}", subscriptionId);
        }
    }

    private async Task AssignCreditAsync(TenantSubscription? tenantSubscription)
    {
        if (tenantSubscription == null)
        {
            _logger.LogError("Tenant subscription is null. Cannot assign credit.");
            return;
        }

        // Get the total credits available for the tenant
        ulong totalCredits = await GetCalculateTotalCreditsForTenantAsync(tenantSubscription.TenantId, tenantSubscription.MaxCredits);

        // Create a new TenantCredit entry for the tenant
        var tenantCredit = new TenantCredit()
        {
            SubscriptionId = tenantSubscription.Id,
            CreditedOn = DateTimeOffset.UtcNow,
            ExpiredOn = tenantSubscription.Frequency == SubscriptionFrequenciesEnum.Monthly
                        ? DateTime.UtcNow.Date.AddMonths(1)
                        : DateTime.UtcNow.Date.AddYears(1),
            AvailableCredits = totalCredits,
            Type = CreditTypesEnum.Subscription,
            TenantId = tenantSubscription.TenantId,
            CreatedByUserId = tenantSubscription.CreatedByUserId,
            LastModifiedByUserId = tenantSubscription.LastModifiedByUserId,
        };

        try
        {
            // Insert the credit into the database
            await _unitOfWork.TenantCreditRepo.InsertAsync(tenantCredit);

            // Persist the changes to the database
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to save the credit for TenantId {TenantId} and SubscriptionId {SubscriptionId}.", tenantCredit.TenantId, tenantCredit.SubscriptionId);
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while assigning credits to TenantId {tenantSubscription.TenantId} for SubscriptionId {tenantSubscription.Id}: {ex.Message}", tenantSubscription.TenantId, tenantSubscription.Id, ex.Message);
        }
    }

    private async Task ProcessPaymentHistoryAsync(JObject webhookPayload, PaymentStatusTypesEnum targetPaymentStatus)
    {
        // Extract Razorpay Payment ID from the payload
        var razorpayPaymentId = webhookPayload["payload"]?["payment"]?["entity"]?["id"]?.ToString();
        if (string.IsNullOrEmpty(razorpayPaymentId))
        {
            _logger.LogWarning("Razorpay Payment ID is missing or invalid in the webhook payload.");
            return;
        }

        try
        {
            // Extract payment details from the webhook payload
            var paymentEntity = webhookPayload["payload"]?["payment"]?["entity"];
            var razorpayCustomerId = paymentEntity?["customer_id"]?.ToString();
            var razorpayPaymentCardId = paymentEntity?["card_id"]?.ToString();

            Guid tenantId = Guid.Empty;

            // Check if Razorpay Customer ID is provided in the payload
            if (string.IsNullOrEmpty(razorpayCustomerId))
            {
                // If no Razorpay Customer ID, fetch the billing detail using Razorpay Order ID
                var razorpayOrderId = paymentEntity?["order_id"]?.ToString();

                // Attempt to fetch the billing detail from the database based on the Razorpay Order ID
                var billingHistory = await _unitOfWork.BillingHistoryRepo
                    .GetByConditionAsync(w => w.RazorpayOrderId == razorpayOrderId)
                    .FirstOrDefaultAsync();

                if (billingHistory == null)
                {
                    _logger.LogWarning("Missing or invalid Razorpay Customer ID in the payload.");
                    return;
                }

                // Extract Tenant ID from the billing detail if found
                tenantId = billingHistory.TenantId;
            }
            else
            {
                // If Razorpay Customer ID is present, fetch tenant using Razorpay Customer ID
                var tenant = await _unitOfWork.TenantRepo
                    .GetByConditionAsync(p => p.RazorpayCustomerId == razorpayCustomerId)
                    .FirstOrDefaultAsync();

                if (tenant == null)
                {
                    _logger.LogWarning("Tenant not found for Razorpay Customer ID: {RazorpayCustomerId}", razorpayCustomerId);
                    return;
                }
                tenantId = tenant.Id;
            }

            // Retrieve payment method from the repository, or create a new one if not found
            var paymentMethod = await _unitOfWork.PaymentMethodRepo
                .GetByConditionAsync(w => w.RazorpayMethodId == razorpayPaymentCardId && w.TenantId == tenantId)
                .FirstOrDefaultAsync();

            if (paymentMethod == null)
            {
                var card = paymentEntity?["card"];
                paymentMethod = new PaymentMethod
                {
                    TenantId = tenantId,
                    RazorpayMethodId = razorpayPaymentCardId,
                    Type = (PaymentMethodTypesEnum)Enum.Parse(typeof(PaymentMethodTypesEnum), paymentEntity?["method"]?.ToString(), ignoreCase: true),
                    Wallet = paymentEntity?["wallet"]?.ToString(),
                    Vpa = paymentEntity?["vpa"]?.ToString(),
                    CardLast4 = card?["last4"]?.ToString(),
                    CardNetwork = card != null ? (CardNetworkTypesEnum?)Enum.Parse(typeof(CardNetworkTypesEnum), card["network"]?.ToString(), ignoreCase: true) : null,
                    CardType = card != null ? (CardTypesEnum?)Enum.Parse(typeof(CardTypesEnum), card["type"]?.ToString(), ignoreCase: true) : null,
                    CardIssuer = card?["issuer"]?.ToString(),
                    Name = card?["name"]?.ToString(),
                    CardInternational = card?["international"]?.Value<bool>() ?? false,
                };

                // Check if payment method already exists to avoid duplicates
                var existingPaymentMethod = await _unitOfWork.PaymentMethodRepo
                    .GetByConditionAsync(w =>
                        w.TenantId == tenantId &&
                        w.CardLast4 == paymentMethod.CardLast4 &&
                        w.CardNetwork == paymentMethod.CardNetwork &&
                        w.CardType == paymentMethod.CardType &&
                        w.CardIssuer == paymentMethod.CardIssuer)
                    .FirstOrDefaultAsync();

                if (existingPaymentMethod == null)
                {
                    // Insert the new payment method into the repository
                    await _unitOfWork.PaymentMethodRepo.InsertAsync(paymentMethod);
                    // Save changes to the database
                    if (!await _unitOfWork.SaveAsync())
                    {
                        _logger.LogError("Failed to save payment method for Razorpay Payment ID: {RazorpayPaymentId}", razorpayPaymentId);
                    }
                }
                else
                {
                    paymentMethod = existingPaymentMethod;
                }
            }

            // Create a new PaymentHistory object
            var paymentHistoryRequest = new PaymentHistory
            {
                RazorpayPaymentId = razorpayPaymentId,
                PaymentMethodId = paymentMethod != null ? paymentMethod.Id : null,
                OrderId = paymentEntity?["order_id"]?.ToString(),
                InvoiceId = paymentEntity?["invoice_id"]?.ToString(),
                Currency = (CurrencyTypesEnum)Enum.Parse(typeof(CurrencyTypesEnum), paymentEntity["currency"]?.ToString(), ignoreCase: true),
                Status = targetPaymentStatus,
                Captured = paymentEntity?["captured"]?.Value<bool>() ?? false,
                Amount = (paymentEntity["amount"]?.Value<int>() ?? 0) / 100m,
                Fee = (paymentEntity["fee"]?.Value<int?>() ?? 0) / 100m,
                Tax = (paymentEntity["tax"]?.Value<int?>() ?? 0) / 100m,
                Description = paymentEntity?["description"]?.ToString(),
                Email = paymentEntity?["email"]?.ToString(),
                Contact = paymentEntity?["contact"]?.ToString(),
                TenantId = tenantId
            };

            // Process the payment history based on its status
            if (targetPaymentStatus == PaymentStatusTypesEnum.Authorized || targetPaymentStatus == PaymentStatusTypesEnum.Failed)
            {
                // Add a new payment history record if the status is "Authorized" or "Failed"
                await _unitOfWork.PaymentHistoryRepo.InsertAsync(paymentHistoryRequest);
            }
            else
            {
                // Try to find an existing payment history record for the same RazorpayPaymentId
                var existingPaymentHistory = await _unitOfWork.PaymentHistoryRepo
                    .GetByConditionAsync(w => w.RazorpayPaymentId == razorpayPaymentId)
                    .FirstOrDefaultAsync();

                if (existingPaymentHistory != null)
                {
                    paymentHistoryRequest.Id = existingPaymentHistory.Id;

                    // Update the existing payment history record with the new data
                    _unitOfWork.PaymentHistoryRepo.Update(paymentHistoryRequest);
                }
            }

            // Save changes to the database
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to save payment history for Razorpay Payment ID: {RazorpayPaymentId}", razorpayPaymentId);
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error processing payment history for Razorpay Payment ID: {RazorpayPaymentId}", razorpayPaymentId);
        }
    }

    private async Task ProcessOrderPaidAsync(JObject webhookPayload)
    {
        // Extract Razorpay Payment ID from the payload
        var razorpayPaymentId = webhookPayload["payload"]?["payment"]?["entity"]?["id"]?.ToString();
        if (string.IsNullOrEmpty(razorpayPaymentId))
        {
            _logger.LogWarning("Razorpay Payment ID is missing or invalid in the webhook payload.");
            return;
        }

        var safeRazorpayPaymentId = razorpayPaymentId.Replace("\r", " ").Replace("\n", " ");

        try
        {
            // Extract payment details from the webhook payload
            var paymentEntity = webhookPayload["payload"]?["payment"]?["entity"];

            // If no Razorpay Customer ID, fetch the billing detail using Razorpay Order ID
            var razorpayOrderId = paymentEntity?["order_id"]?.ToString();
            var safeRazorpayOrderId = (razorpayOrderId ?? string.Empty).Replace("\r", " ").Replace("\n", " ");

            // Attempt to fetch the billing detail from the database based on the Razorpay Order ID
            var tenantId = await _unitOfWork.BillingHistoryRepo
                .GetByConditionAsync(w => w.RazorpayOrderId == razorpayOrderId)
                .Select(w => (Guid?)w.TenantId)
                .FirstOrDefaultAsync();

            if (!tenantId.HasValue)
            {
                _logger.LogWarning("Billing history not found for Razorpay Order ID: {RazorpayOrderId}.", safeRazorpayOrderId);
                return;
            }

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"tenant-billing:{tenantId.Value}");
                var lockedBillingHistory = await _unitOfWork.BillingHistoryRepo
                    .GetByConditionAsync(w => w.RazorpayOrderId == razorpayOrderId)
                    .Include(i => i.BillingDetail)
                    .FirstOrDefaultAsync();

                if (lockedBillingHistory == null)
                {
                    _logger.LogWarning("Billing history not found after acquiring the billing lock for Razorpay Order ID: {RazorpayOrderId}.", safeRazorpayOrderId);
                    return;
                }

                await ApplyOrderPaidAsync(lockedBillingHistory, paymentEntity, razorpayPaymentId);
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error processing payment history for Razorpay Payment ID: {RazorpayPaymentId}", safeRazorpayPaymentId);
            throw;
        }
    }

    private async Task ApplyOrderPaidAsync(BillingHistory billingHistory, JToken? paymentEntity, string razorpayPaymentId)
    {
        var safeRazorpayPaymentId = razorpayPaymentId.Replace("\r", " ").Replace("\n", " ");
        var paymentStatus = (PaymentStatusTypesEnum)Enum.Parse(typeof(PaymentStatusTypesEnum), paymentEntity?["status"]?.ToString(), ignoreCase: true);
        if (billingHistory.PaymentStatus == PaymentStatusTypesEnum.Captured)
            return;

        var paidAmountMinor = paymentEntity?["amount"]?.Value<decimal?>();
        if (paidAmountMinor.HasValue)
        {
            billingHistory.Amount = paidAmountMinor.Value / 100m;
        }

        var paidCurrency = paymentEntity?["currency"]?.ToString();
        if (!string.IsNullOrWhiteSpace(paidCurrency) && Enum.TryParse<CurrencyTypesEnum>(paidCurrency, ignoreCase: true, out var currency))
        {
            billingHistory.Currency = currency;
        }

        billingHistory.PaymentStatus = paymentStatus;
        billingHistory.RazorpayPaymentId = razorpayPaymentId;
        billingHistory.LastModifiedByUserId = billingHistory.LastModifiedByUserId;

        _unitOfWork.BillingHistoryRepo.Update(billingHistory);

        if (!await _unitOfWork.SaveAsync(checkHasChanges: true))
        {
            _logger.LogError("Failed to update billing detail for Razorpay Payment ID: {RazorpayPaymentId}", safeRazorpayPaymentId);
            throw new InvalidOperationException($"Failed to update billing detail for Razorpay Payment ID: {safeRazorpayPaymentId}");
        }

        // If the billing history has an associated subscription, handle subscription renewal
        if (billingHistory.SubscriptionId != null)
        {
            var tenant = await _unitOfWork.TenantRepo
                .GetByConditionAsync(w => w.Id == billingHistory.TenantId)
                .FirstOrDefaultAsync();
            var appliesIndiaTax = tenant?.Country == CountriesEnum.India;

            // Fetch the tenant subscription to update it
            var tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                .GetByConditionAsync(w => w.Id == billingHistory.SubscriptionId)
                .FirstOrDefaultAsync();

            if (tenantSubscription == null)
            {
                _logger.LogWarning(
                    "Subscription {SubscriptionId} not found for paid order {RazorpayOrderId}; skipping renewal.",
                    billingHistory.SubscriptionId,
                    billingHistory.RazorpayOrderId);
                return;
            }

            SubscriptionPlan? pendingPlan = null;
            if (tenantSubscription.PendingPlanId.HasValue)
            {
                pendingPlan = await _unitOfWork.SubscriptionPlanRepo
                    .GetByConditionAsync(w => w.Id == tenantSubscription.PendingPlanId.Value)
                    .FirstOrDefaultAsync();
            }

            var currentPlan = await _unitOfWork.SubscriptionPlanRepo
                .GetByConditionAsync(w => w.Id == tenantSubscription.PlanId)
                .FirstOrDefaultAsync();

            var hasPricedSnapshot =
                billingHistory.PricedPlanId.HasValue &&
                billingHistory.PricedAmount.HasValue &&
                billingHistory.PricedCurrency.HasValue;

            bool paymentMatchesPendingPlan;
            bool paymentMatchesCurrentPlan;
            if (hasPricedSnapshot)
            {
                var paymentMatchesPricedSnapshot = PaymentMatchesPricing(
                    paymentEntity,
                    billingHistory.PricedAmount!.Value,
                    billingHistory.PricedCurrency!.Value);
                paymentMatchesPendingPlan =
                    paymentMatchesPricedSnapshot &&
                    pendingPlan != null &&
                    billingHistory.PricedPlanId == tenantSubscription.PendingPlanId;
                paymentMatchesCurrentPlan =
                    paymentMatchesPricedSnapshot &&
                    currentPlan != null &&
                    billingHistory.PricedPlanId == tenantSubscription.PlanId;
            }
            else
            {
                paymentMatchesPendingPlan = PaymentMatchesPlan(paymentEntity, pendingPlan, appliesIndiaTax);
                paymentMatchesCurrentPlan = PaymentMatchesPlan(paymentEntity, currentPlan, appliesIndiaTax);
            }

            if (hasPricedSnapshot && (paymentMatchesPendingPlan || paymentMatchesCurrentPlan))
            {
                var matchedPlan = paymentMatchesPendingPlan ? pendingPlan : currentPlan;
                if (matchedPlan != null &&
                    (matchedPlan.Currency != billingHistory.PricedCurrency!.Value ||
                     CalculatePlanAmount(matchedPlan, appliesIndiaTax) != billingHistory.PricedAmount!.Value))
                {
                    _logger.LogWarning(
                        "Paid order {RazorpayOrderId} matched its pricing snapshot {PricedAmount} {PricedCurrency}, but plan {PlanId} now prices at {CurrentAmount} {CurrentCurrency}; applying the current plan details.",
                        billingHistory.RazorpayOrderId,
                        billingHistory.PricedAmount!.Value,
                        billingHistory.PricedCurrency!.Value,
                        matchedPlan.Id,
                        CalculatePlanAmount(matchedPlan, appliesIndiaTax),
                        matchedPlan.Currency);
                }
            }

            var pendingPlanWasDeleted = tenantSubscription.PendingPlanId.HasValue && pendingPlan == null;
            if (pendingPlanWasDeleted)
            {
                tenantSubscription.PendingPlanId = null;
                tenantSubscription.PendingFrequency = null;
            }

            if (!paymentMatchesPendingPlan && !paymentMatchesCurrentPlan)
            {
                _logger.LogWarning(
                    "Payment for order {RazorpayOrderId} does not match the pricing of subscription {SubscriptionId}'s current or scheduled plan; skipping renewal and credits.",
                    billingHistory.RazorpayOrderId,
                    tenantSubscription.Id);

                if (pendingPlanWasDeleted)
                {
                    _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);
                    if (!await _unitOfWork.SaveAsync(checkHasChanges: true))
                    {
                        _logger.LogError("Failed to clear deleted pending plan for subscription {SubscriptionId} for Razorpay Payment ID: {RazorpayPaymentId}", tenantSubscription.Id, safeRazorpayPaymentId);
                        throw new InvalidOperationException($"Failed to clear deleted pending plan for subscription {tenantSubscription.Id} for Razorpay Payment ID: {safeRazorpayPaymentId}");
                    }
                }

                return;
            }

            var paidPlan = paymentMatchesPendingPlan && pendingPlan != null ? pendingPlan : currentPlan;
            if (paidPlan == null)
            {
                _logger.LogWarning(
                    "Payment for order {RazorpayOrderId} does not match the pricing of subscription {SubscriptionId}'s current or scheduled plan; skipping renewal and credits.",
                    billingHistory.RazorpayOrderId,
                    tenantSubscription.Id);
                return;
            }

            var activeSubscriptions = await TenantSubscriptionHelpers.GetActiveSubscriptionsForFitAsync(_unitOfWork, billingHistory.TenantId);
            var containerName = string.IsNullOrEmpty(tenant?.ContainerName)
                ? TenantContainerUtil.GenerateName(tenant?.Name ?? string.Empty)
                : tenant.ContainerName;
            var refusalReason = await TenantSubscriptionHelpers.GetDowngradeLimitErrorAsync(
                _unitOfWork,
                _azureBlobStorageService,
                billingHistory.TenantId,
                containerName,
                activeSubscriptions,
                paidPlan);
            var actorUserId = tenant != null && tenant.LastModifiedByUserId != Guid.Empty
                ? tenant.LastModifiedByUserId
                : tenantSubscription.LastModifiedByUserId != Guid.Empty
                    ? tenantSubscription.LastModifiedByUserId
                    : tenantSubscription.CreatedByUserId;

            if (refusalReason != null)
            {
                _logger.LogWarning(
                    "Subscription activation refused after order payment for SubscriptionId {SubscriptionId}: {Message}",
                    tenantSubscription.Id,
                    refusalReason);

                var wasActive = tenantSubscription.IsActive;
                tenantSubscription.PendingPlanId = null;
                tenantSubscription.PendingFrequency = null;
                if (!wasActive)
                {
                    tenantSubscription.IsActive = false;
                    tenantSubscription.Status = SubscriptionStatusTypesEnum.Cancelled;
                }
                tenantSubscription.LastModifiedByUserId = actorUserId;
                _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);
                await _unitOfWork.SaveAsync();

                await SendActivationRefusalEmailAsync(tenantSubscription, paidPlan.Name, refusalReason, billingHistory.RazorpayPaymentId);
                return;
            }

            await TenantSubscriptionHelpers.DeactivateActiveSubscriptionsAsync(_unitOfWork, billingHistory.TenantId, tenantSubscription.Id, actorUserId);

            if (paymentMatchesPendingPlan && pendingPlan != null)
            {
                tenantSubscription.PlanId = pendingPlan.Id;
                tenantSubscription.Frequency = pendingPlan.Frequency;
                tenantSubscription.MaxCredits = pendingPlan.MaxCredits;
                tenantSubscription.MaxPublishedItems = 0;
                tenantSubscription.HistoryRetentionDays = pendingPlan.HistoryRetentionDays;
                tenantSubscription.MaxSpaces = pendingPlan.MaxSpaces;
                tenantSubscription.StorageLimitMB = pendingPlan.StorageLimitMB;
                tenantSubscription.MaxUsers = pendingPlan.MaxUsers;
                tenantSubscription.PendingPlanId = null;
                tenantSubscription.PendingFrequency = null;
            }
            else if (pendingPlan != null)
            {
                _logger.LogWarning(
                    "Payment for order {RazorpayOrderId} does not match scheduled plan {PendingPlanId} price/currency; keeping the current plan and scheduled change.",
                    billingHistory.RazorpayOrderId,
                    pendingPlan.Id);
            }

            // Activate the tenant subscription and calculate the next billing date
            tenantSubscription.MaxPublishedItems = 0;
            tenantSubscription.Status = SubscriptionStatusTypesEnum.Active;
            tenantSubscription.IsActive = true;

            // Determine the base date (either now or the existing NextBillingDate)
            DateTime baseDate = tenantSubscription.NextBillingDate.UtcDateTime.Date <= DateTime.UtcNow.Date
                ? DateTime.UtcNow.Date
                : tenantSubscription.NextBillingDate.UtcDateTime.Date;

            // Adjust the NextBillingDate based on the frequency (monthly or yearly)
            tenantSubscription.NextBillingDate = new DateTimeOffset(
                tenantSubscription.Frequency switch
                {
                    SubscriptionFrequenciesEnum.Monthly => baseDate.AddMonths(1),
                    SubscriptionFrequenciesEnum.Yearly => baseDate.AddYears(1),
                    _ => tenantSubscription.NextBillingDate.UtcDateTime.Date // Retain the original date if frequency is not monthly/yearly
                },
                TimeSpan.Zero);

            // Update the tenant subscription in the database
            _unitOfWork.TenantSubscriptionRepo.Update(tenantSubscription);

            // Save changes and log an error if the update fails
            if (!await _unitOfWork.SaveAsync(checkHasChanges: true))
            {
                _logger.LogError("Failed to update subscription for Razorpay Payment ID: {RazorpayPaymentId}", safeRazorpayPaymentId);
                throw new InvalidOperationException($"Failed to update subscription for Razorpay Payment ID: {safeRazorpayPaymentId}");
            }

            // Calculate total credits available for the tenant
            ulong totalCredits = await GetCalculateTotalCreditsForTenantAsync(tenantSubscription.TenantId, (ulong)tenantSubscription.MaxCredits);

            // Create a new TenantCredit entry based on subscription
            var tenantCredit = new TenantCredit()
            {
                AvailableCredits = totalCredits,
                Type = CreditTypesEnum.Subscription,
                CreditedOn = DateTimeOffset.UtcNow,
                ExpiredOn = tenantSubscription.NextBillingDate.UtcDateTime.Date,
                SubscriptionId = tenantSubscription.Id,
                TenantId = billingHistory.TenantId,
                CreatedByUserId = tenantSubscription.CreatedByUserId,
                LastModifiedByUserId = tenantSubscription.CreatedByUserId,
            };

            // Insert new TenantCredit record into the database
            await _unitOfWork.TenantCreditRepo.InsertAsync(tenantCredit);

            // Save changes and log an error if saving fails
            if (!await _unitOfWork.SaveAsync(checkHasChanges: true))
            {
                _logger.LogError("Failed to save tenant credits for Razorpay Payment ID: {RazorpayPaymentId}", safeRazorpayPaymentId);
                throw new InvalidOperationException($"Failed to save tenant credits for Razorpay Payment ID: {safeRazorpayPaymentId}");
            }
        }
        else
        {
            // Get the total credits available for the tenant
            ulong totalCredits = await GetCalculateTotalCreditsForTenantAsync(billingHistory.TenantId, (ulong)billingHistory.Quantity);

            // Create a new TenantCredit entry for the tenant
            var tenantCredit = new TenantCredit()
            {
                AvailableCredits = totalCredits,
                Type = CreditTypesEnum.TopUp,
                CreditedOn = DateTimeOffset.UtcNow,
                ExpiredOn = DateTime.UtcNow.Date.AddYears(1),
                SubscriptionId = billingHistory.BillingDetail.SubscriptionId,
                TenantId = billingHistory.TenantId,
                CreatedByUserId = billingHistory.CreatedByUserId,
                LastModifiedByUserId = billingHistory.CreatedByUserId,
            };

            await _unitOfWork.TenantCreditRepo.InsertAsync(tenantCredit);

            // Save changes to the database
            if (!await _unitOfWork.SaveAsync(checkHasChanges: true))
            {
                _logger.LogError("Failed to save tenant credits for Razorpay Payment ID: {RazorpayPaymentId}", safeRazorpayPaymentId);
                throw new InvalidOperationException($"Failed to save tenant credits for Razorpay Payment ID: {safeRazorpayPaymentId}");
            }
        }
    }

    private static decimal CalculatePlanAmount(SubscriptionPlan plan, bool appliesIndiaTax)
    {
        var amount = plan.Price;
        if (appliesIndiaTax)
            amount = Math.Round(amount * 1.18m, 2);
        return amount;
    }

    private static bool PaymentMatchesPricing(JToken? paymentEntity, decimal expectedAmount, CurrencyTypesEnum expectedCurrency)
    {
        var paidAmountMinor = paymentEntity?["amount"]?.Value<decimal?>();
        var paidCurrency = paymentEntity?["currency"]?.ToString();
        if (!paidAmountMinor.HasValue ||
            string.IsNullOrWhiteSpace(paidCurrency) ||
            !Enum.TryParse<CurrencyTypesEnum>(paidCurrency, ignoreCase: true, out var currency) ||
            currency != expectedCurrency)
        {
            return false;
        }

        return paidAmountMinor.Value / 100m == expectedAmount;
    }

    private static bool PaymentMatchesPlan(JToken? paymentEntity, SubscriptionPlan? plan, bool appliesIndiaTax)
    {
        if (plan == null || plan.Price <= 0)
            return false;

        return PaymentMatchesPricing(paymentEntity, CalculatePlanAmount(plan, appliesIndiaTax), plan.Currency);
    }

    private async Task SendActivationRefusalEmailAsync(TenantSubscription subscription, string planName, string refusalReason, string? razorpayPaymentId)
    {
        try
        {
            var tenantAdmin = await _unitOfWork.AccountUserRepo
                .GetByConditionAsync(u => u.Id == subscription.CreatedByUserId)
                .FirstOrDefaultAsync();
            var adminEmail = tenantAdmin?.Email;
            var subject = $"Subscription change not activated: {planName}";
            var content =
                $"<p>The paid plan change to <strong>{System.Net.WebUtility.HtmlEncode(planName)}</strong> was not activated because current usage exceeds the plan limits.</p>" +
                $"<p><strong>Reason:</strong> {System.Net.WebUtility.HtmlEncode(refusalReason)}</p>" +
                $"<p><strong>Razorpay payment ID:</strong> {System.Net.WebUtility.HtmlEncode(razorpayPaymentId ?? "N/A")}</p>" +
                $"<p><strong>Subscription ID:</strong> {subscription.Id}</p>" +
                "<p>The previous plan remains active. The payment has been recorded and our team will review it for a refund.</p>";

            var isEmailSent = string.IsNullOrWhiteSpace(adminEmail)
                ? await _emailService.SendEmail(ACCOUNT_EMAIL, subject, content)
                : await _emailService.SendEmail(adminEmail, subject, content, ccEmailAddresses: ACCOUNT_EMAIL);

            if (!isEmailSent)
            {
                _logger.LogError("Failed to send subscription activation refusal email for SubscriptionId {SubscriptionId}.", subscription.Id);
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error sending subscription activation refusal email for SubscriptionId {SubscriptionId}.", subscription.Id);
        }
    }

    private async Task ProcessInvoicePaidAsync(JObject json)
    {
        // Extract the subscription ID from the webhook payload
        var subscriptionId = json["payload"]?["invoice"]?["entity"]?["subscription_id"]?.ToString();
        if (string.IsNullOrEmpty(subscriptionId))
        {
            _logger.LogWarning("Billing processing skipped: Subscription ID is missing from the webhook payload.");
            return;
        }


        try
        {
            // Extract payment details from the webhook payload
            var amountPaid = json["payload"]?["invoice"]?["entity"]?["amount"]?.ToObject<int?>();
            var invoiceLink = json["payload"]?["invoice"]?["entity"]?["short_url"]?.ToObject<string?>();

            // Retrieve the payment entity from the payload
            var paymentEntity = json["payload"]?["payment"]?["entity"] as JObject;

            // Retrieve the tenant subscription from the database
            var tenantSubscription = await _unitOfWork.TenantSubscriptionRepo
                 .GetByConditionAsync(w => w.RazorpaySubscriptionId == subscriptionId)
                 .Include(i => i.Plan)
                 .FirstOrDefaultAsync();

            if (tenantSubscription == null)
            {
                _logger.LogWarning("Billing processing failed: Subscription with ID {SubscriptionId} not found in the system.", subscriptionId);
                return;
            }

            // Retrieve the most recent billing record for the tenant with valid contact and address details
            var lastBillingDetail = await _unitOfWork.BillingDetailRepo
                .GetByConditionAsync(w => w.TenantId == tenantSubscription.TenantId)
                .OrderByDescending(o => o.CreatedOn)
                .FirstOrDefaultAsync();

            // Extract Razorpay Payment ID from the payment entity
            var razorpayPaymentId = paymentEntity["id"]?.ToString();

            // Check if a billing record already exists for this Razorpay payment and subscription
            var existingHistoryDetail = await _unitOfWork.BillingHistoryRepo
                .GetByConditionAsync(w =>
                    w.TenantId == tenantSubscription.TenantId &&
                    w.BillingDetailId == lastBillingDetail.Id &&
                    (w.RazorpayPaymentId == razorpayPaymentId || w.RazorpayPaymentId == null)
                )
                .FirstOrDefaultAsync();

            if (existingHistoryDetail != null)
            {
                // Update the existing billing record if found
                _logger.LogInformation("Updating existing billing record for Razorpay Payment ID {RazorpayPaymentId}", razorpayPaymentId);

                existingHistoryDetail.Amount = paymentEntity["amount"]?.ToObject<int?>() / 100 ?? 0;
                existingHistoryDetail.InvoiceLink = invoiceLink;
                existingHistoryDetail.RazorpayInvoiceId = paymentEntity["invoice_id"]?.ToObject<string?>() ?? string.Empty;
                existingHistoryDetail.RazorpayOrderId = paymentEntity["order_id"]?.ToObject<string?>() ?? string.Empty;
                existingHistoryDetail.PaymentStatus = (PaymentStatusTypesEnum)Enum.Parse(typeof(PaymentStatusTypesEnum), paymentEntity["status"]?.ToString(), ignoreCase: true);
                existingHistoryDetail.LastModifiedByUserId = tenantSubscription.CreatedByUserId;

                // Save the updated billing record
                _unitOfWork.BillingHistoryRepo.Update(existingHistoryDetail);
            }
            else
            {
                // Create a new billing record if no existing record is found
                _logger.LogInformation("Creating new billing record for Razorpay Payment ID {RazorpayPaymentId}", razorpayPaymentId);

                var billingHistory = new BillingHistory
                {
                    BillingDetailId = lastBillingDetail.Id,
                    Amount = paymentEntity["amount"]?.ToObject<int?>() / 100 ?? 0,
                    InvoiceLink = invoiceLink,
                    Type = CreditTypesEnum.Subscription,
                    RazorpayInvoiceId = paymentEntity["invoice_id"]?.ToObject<string?>() ?? string.Empty,
                    RazorpayPaymentId = paymentEntity["id"]?.ToObject<string?>() ?? string.Empty,
                    RazorpayOrderId = paymentEntity["order_id"]?.ToObject<string?>() ?? string.Empty,
                    PaymentStatus = (PaymentStatusTypesEnum)Enum.Parse(typeof(PaymentStatusTypesEnum), paymentEntity["status"]?.ToString(), ignoreCase: true),
                    Currency = (CurrencyTypesEnum)Enum.Parse(typeof(CurrencyTypesEnum), paymentEntity["currency"]?.ToString(), ignoreCase: true),
                    CreatedByUserId = tenantSubscription.CreatedByUserId,
                    LastModifiedByUserId = tenantSubscription.CreatedByUserId,
                    TenantId = tenantSubscription.TenantId
                };

                // Save the new billing record to the database
                await _unitOfWork.BillingHistoryRepo.InsertAsync(billingHistory);
            }

            // Commit changes to the database
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to save billing record for Subscription ID {SubscriptionId}.", subscriptionId);
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while processing billing details for Razorpay Subscription ID {SubscriptionId}", subscriptionId);
        }
    }

    public async Task<ulong> GetCalculateTotalCreditsForTenantAsync(Guid tenantId, ulong maxCredits)
    {
        // Set totalCredits initially to the maxCredits value provided
        ulong totalCredits = maxCredits;

        // Fetch all credits with negative balance for the tenant
        var availableCredits = await _unitOfWork.TenantCreditRepo
            .GetByConditionAsync(w => w.TenantId == tenantId && w.AvailableCredits < 0)
            .ToListAsync();

        // If no negative credits are found, return maxCredits
        if (!availableCredits.Any())
        {
            return totalCredits;
        }

        // Sum up all negative available credits (using long to avoid overflow in summing)
        long totalNegativeCredits = availableCredits.Sum(a => (long)a.AvailableCredits);

        // Calculate total credits (long type for safety)
        long credits = (long)maxCredits + totalNegativeCredits;

        // Ensure the total doesn't exceed the maximum value for ulong and is non-negative
        totalCredits = (ulong)Math.Min((decimal)Math.Max((decimal)credits, 0), (decimal)ulong.MaxValue);

        // Set all available credits to zero
        availableCredits.ForEach(f => f.AvailableCredits = 0);

        // Save the changes to the database
        _unitOfWork.TenantCreditRepo.Update(availableCredits);

        // Log any issues saving the updated data
        if (!await _unitOfWork.SaveAsync())
        {
            _logger.LogError("Failed to save updated credit data for TenantId: {TenantId}.", tenantId);
        }
        return totalCredits;
    }

    private async Task SendPaymentEmailNotificationAsync(bool isPaymentSuccess, JObject webhookPayload)
    {
        try
        {
            // Extract the main payment entity from Razorpay webhook
            var paymentEntity = webhookPayload?["payload"]?["payment"]?["entity"];
            if (paymentEntity == null)
            {
                _logger.LogWarning("Payment entity is missing in the webhook payload.");
                return;
            }

            // Extract core identifiers
            var razorpayPaymentId = paymentEntity["id"]?.ToString();
            var razorpayOrderId = paymentEntity["order_id"]?.ToString();

            if (string.IsNullOrWhiteSpace(razorpayOrderId))
            {
                _logger.LogWarning("Razorpay Order ID is missing in webhook payload.");
                return;
            }

            // Retrieve billing history including the user
            var billingHistory = await _unitOfWork.BillingHistoryRepo
                .GetByConditionAsync(w => w.RazorpayOrderId == razorpayOrderId)
                .Include(i => i.CreatedByUser)
                .FirstOrDefaultAsync();

            if (billingHistory?.CreatedByUser == null || string.IsNullOrWhiteSpace(billingHistory.CreatedByUser.Email))
            {
                _logger.LogWarning("Billing history or user email not found for RazorpayOrderId: {OrderId}", razorpayOrderId);
                return;
            }

            var toEmail = billingHistory.CreatedByUser.Email;

            // Determine payment method details for email
            var method = paymentEntity["method"]?.ToString();
            string paymentDetails = method switch
            {
                "card" => $"{paymentEntity["card"]?["network"] ?? "Card"} **** {paymentEntity["card"]?["last4"]}",
                "upi" => $"UPI ({paymentEntity["vpa"]?.ToString()})",
                _ => method?.ToUpper() ?? "Unknown"
            };

            // Initialize placeholders for the email template
            var placeholderValues = new Dictionary<string, string>
            {
                { "{{UserName}}", $"{billingHistory.CreatedByUser.FirstName} {billingHistory.CreatedByUser.LastName}" },
                { "{{Amount}}", $"{billingHistory.Currency} {billingHistory.Amount}" },
                { "{{PaymentId}}", razorpayPaymentId },
                { "{{DateTime}}", $"{DateTimeOffset.UtcNow:MMM dd, yyyy · hh:mm tt} - UTC" },
                { "{{PaymentMethod}}", paymentDetails }
            };

            // Determine email template and add extra placeholders based on billing type
            EmailTypesEnum emailType;

            switch (billingHistory.Type)
            {
                case CreditTypesEnum.Subscription:
                    // Retrieve subscription plan details
                    var subscription = await _unitOfWork.TenantSubscriptionRepo
                        .GetByConditionAsync(w => w.Id == billingHistory.SubscriptionId)
                        .Include(i => i.Plan)
                        .SingleOrDefaultAsync();


                    // Determine the next billing date based on the subscription frequency
                    var nextBillingDate = subscription.Frequency switch
                    {
                        SubscriptionFrequenciesEnum.Monthly => subscription.NextBillingDate.Date.AddMonths(1),
                        SubscriptionFrequenciesEnum.Yearly => subscription.NextBillingDate.Date.AddYears(1),
                        _ => subscription.NextBillingDate
                    };

                    placeholderValues.Add("{{PlanName}}", subscription?.Plan?.Name ?? "N/A");

                    if (isPaymentSuccess)
                    {
                        emailType = EmailTypesEnum.SubscriptionPaymentSuccess;
                        placeholderValues.Add("{{BillingFrequency}}", subscription?.Plan?.Frequency.ToString());
                        placeholderValues.Add("{{NextBillingDate}}", $"{nextBillingDate.ToString("MMM dd, yyyy")}");
                    }
                    else
                    {
                        emailType = EmailTypesEnum.SubscriptionPaymentFailed;
                        var failureReason = paymentEntity["error_description"]?.ToString()
                                            ?? paymentEntity["error_reason"]?.ToString()
                                            ?? "Payment failed due to an unknown reason.";
                        placeholderValues.Add("{{FailureReason}}", failureReason);
                    }
                    break;

                case CreditTypesEnum.TopUp:
                    if (isPaymentSuccess)
                    {
                        emailType = EmailTypesEnum.CreditTopUpPaymentSuccess;
                        placeholderValues.Add("{{CreditsAdded}}", billingHistory.Quantity.ToString());
                    }
                    else
                    {
                        emailType = EmailTypesEnum.CreditTopUpPaymentFailed;
                        var failureReason = paymentEntity["error_description"]?.ToString()
                                            ?? paymentEntity["error_reason"]?.ToString()
                                            ?? "Payment failed due to an unknown reason.";
                        placeholderValues.Add("{{FailureReason}}", failureReason);
                    }
                    break;

                default:
                    _logger.LogWarning("Unsupported billing type: {BillingType}", billingHistory.Type);
                    return;
            }

            // Send the email using the selected template
            var isEmailSent = await _emailService.SendEmailUsingTemplate(
                emailType: emailType,
                toEmailAddress: toEmail,
                placeholderValues: placeholderValues,
                bccEmailAddresses: ACCOUNT_EMAIL);

            if (!isEmailSent)
            {
                _logger.LogError("Failed to send email to {Email} with template {EmailType}", toEmail, emailType);
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while processing payment email notification.");
        }
    }
}
