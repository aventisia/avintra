namespace WorkspaceAPIs.Services;

public class QueueTransactionEventService : IQueueTransactionEventService
{
    private readonly ILogger<QueueTransactionEventService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IHttpContextAccessor _httpContextAccessor;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly Guid _userId;
    private readonly string _displayName;

    public QueueTransactionEventService(
        ILogger<QueueTransactionEventService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService,
        EnvironmentConfig environmentConfig)
    {
        _userId = Guid.Parse(
            httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ??
            Guid.Empty.ToString());
        _displayName = GetDisplayName(httpContextAccessor.HttpContext?.User);

        _logger = logger;
        _unitOfWork = unitOfWork;
        _httpContextAccessor = httpContextAccessor;
        _currentTenantService = currentTenantService;
        _environmentConfig = environmentConfig;
    }

    private Task<QueueRunClaim?> GetRunClaimAsync()
        => QueueAccessHelpers.GetRunClaimAsync(
            _httpContextAccessor.HttpContext,
            _environmentConfig,
            _unitOfWork,
            _currentTenantService.CurrentTenantId);

    private Task<QueueAccessInfo> GetAccessAsync(Queue queue, QueueRunClaim? runClaim)
        => QueueAccessHelpers.GetAccessAsync(
            queue,
            _userId,
            _unitOfWork,
            runClaim,
            _currentTenantService.CurrentSpaceId);

    private static bool IsQueueInRequestEnvironment(Queue? queue, Guid tenantId, ConfigureEnvironmentType envType)
        => queue != null && queue.TenantId == tenantId && queue.EnvType == envType;

    // Returns the user's display name (First Name + Last Name) from the "name" claim,
    // falling back to the username/email if the claim is missing.
    private static string GetDisplayName(System.Security.Claims.ClaimsPrincipal? user)
    {
        // The JWT "name" claim is mapped to ClaimTypes.Name by the default inbound
        // claim type map, so check both the mapped type and the raw short name.
        var name = user?.FindFirstValue(System.Security.Claims.ClaimTypes.Name)
                   ?? user?.FindFirstValue("name");
        if (!string.IsNullOrWhiteSpace(name)) return name;

        return user?.FindFirstValue("uname") ?? string.Empty;
    }

    // Retrieves all events associated with the specified queue transaction.
    public async Task<ServiceResponse<IEnumerable<QueueTransactionEventDto>>> GetQueueTransactionEventsAsync(Guid queueTransactionId)
    {
        // Initialize the service response with a default failure message.
        var serviceResponse = new ServiceResponse<IEnumerable<QueueTransactionEventDto>>
        {
            Data = null,
            Message = "Failed to retrieve queue transaction events. Please try again later."
        };

        try
        {
            var tenantId = _currentTenantService.CurrentTenantId;
            var queueTransaction = await _unitOfWork.QueueTransactionRepo
                .GetByConditionAsync(w => w.TenantId == tenantId && w.Id == queueTransactionId)
                .IgnoreQueryFilters()
                .Include(i => i.Queue)
                .AsNoTracking()
                .SingleOrDefaultAsync();

            if (queueTransaction == null ||
                !IsQueueInRequestEnvironment(queueTransaction.Queue, tenantId, _currentTenantService.CurrentEnvType))
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue transaction not found.";
                return serviceResponse;
            }

            var access = await GetAccessAsync(queueTransaction.Queue!, await GetRunClaimAsync());
            if (!access.CanRead)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to this queue.";
                return serviceResponse;
            }

            // Retrieve all events associated with the specified queue transaction.
            var queueTransactionEvents = await _unitOfWork.QueueTransactionEventRepo
                .GetByConditionAsync(w => w.TenantId == tenantId && w.QueueTransactionId == queueTransactionId)
                .IgnoreQueryFilters()
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .OrderBy(o => o.CreatedOn)
                .AsNoTracking()
                .ToListAsync();

            // Build the successful response.
            serviceResponse.Data = queueTransactionEvents.Adapt<IEnumerable<QueueTransactionEventDto>>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queue transaction events retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "An error occurred while retrieving queue transaction events for QueueTransactionId: {QueueTransactionId}.",
                queueTransactionId);
        }

        return serviceResponse;
    }


    // Retrieves the details of a specific queue transaction event.
    public async Task<ServiceResponse<QueueTransactionEventDto>> GetQueueTransactionEventByIdAsync(Guid queueTransactionEventId)
    {
        // Initialize the service response with a default failure message.
        var serviceResponse = new ServiceResponse<QueueTransactionEventDto>
        {
            Data = null,
            Message = "Failed to retrieve the queue transaction event. Please try again later."
        };

        try
        {
            var tenantId = _currentTenantService.CurrentTenantId;
            // Retrieve the queue transaction event with its related data.
            var queueTransactionEvent = await _unitOfWork.QueueTransactionEventRepo
                .GetByConditionAsync(w => w.TenantId == tenantId && w.Id == queueTransactionEventId)
                .IgnoreQueryFilters()
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .Include(i => i.QueueTransaction!)
                    .ThenInclude(t => t.Queue)
                .AsNoTracking()
                .SingleOrDefaultAsync();

            // Ensure the queue transaction event exists.
            if (queueTransactionEvent?.QueueTransaction?.Queue == null ||
                !IsQueueInRequestEnvironment(queueTransactionEvent.QueueTransaction.Queue, tenantId, _currentTenantService.CurrentEnvType))
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue transaction event not found.";
                return serviceResponse;
            }

            var access = await GetAccessAsync(queueTransactionEvent.QueueTransaction.Queue, await GetRunClaimAsync());
            if (!access.CanRead)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to this queue.";
                return serviceResponse;
            }

            // Map the entity to the DTO and build the successful response.
            serviceResponse.Data = queueTransactionEvent.Adapt<QueueTransactionEventDto>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queue transaction event retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "An error occurred while retrieving queue transaction event {QueueTransactionEventId}.",
                queueTransactionEventId);
        }

        return serviceResponse;
    }

    // Creates a new queue transaction event.
    public async Task<ServiceResponse<QueueTransactionEventDto>> CreateQueueTransactionEventAsync(
        QueueTransactionEventDto queueTransactionEventDto)
    {
        var serviceResponse = new ServiceResponse<QueueTransactionEventDto>
        {
            Data = null,
            Message = "Failed to create the queue transaction event. Please try again later."
        };

        try
        {
            var tenantId = _currentTenantService.CurrentTenantId;
            var queueTransaction = await _unitOfWork.QueueTransactionRepo
                .GetByConditionAsync(w => w.TenantId == tenantId && w.Id == queueTransactionEventDto.QueueTransactionId)
                .IgnoreQueryFilters()
                .Include(i => i.Queue)
                .SingleOrDefaultAsync();

            if (queueTransaction?.Queue == null ||
                !IsQueueInRequestEnvironment(queueTransaction.Queue, tenantId, _currentTenantService.CurrentEnvType))
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue transaction not found.";
                return serviceResponse;
            }

            var access = await GetAccessAsync(queueTransaction.Queue, await GetRunClaimAsync());
            if (!access.CanProcess)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to process this queue.";
                return serviceResponse;
            }

            return await CreateQueueTransactionEventCoreAsync(queueTransactionEventDto, queueTransaction);
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "An error occurred while creating a queue transaction event for QueueTransactionId {QueueTransactionId}.",
                queueTransactionEventDto.QueueTransactionId);
        }

        return serviceResponse;
    }

    // Creates a new queue transaction event after the caller has authorized the work item action.
    public async Task<ServiceResponse<QueueTransactionEventDto>> CreateInternalQueueTransactionEventAsync(
        QueueTransactionEventDto queueTransactionEventDto)
    {
        var serviceResponse = new ServiceResponse<QueueTransactionEventDto>
        {
            Data = null,
            Message = "Failed to create the queue transaction event. Please try again later."
        };

        try
        {
            var tenantId = _currentTenantService.CurrentTenantId;
            var queueTransaction = await _unitOfWork.QueueTransactionRepo
                .GetByConditionAsync(w => w.TenantId == tenantId && w.Id == queueTransactionEventDto.QueueTransactionId)
                .IgnoreQueryFilters()
                .Include(i => i.Queue)
                .SingleOrDefaultAsync();

            if (queueTransaction?.Queue == null ||
                !IsQueueInRequestEnvironment(queueTransaction.Queue, tenantId, _currentTenantService.CurrentEnvType))
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue transaction not found.";
                return serviceResponse;
            }

            return await CreateQueueTransactionEventCoreAsync(queueTransactionEventDto, queueTransaction);
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "An error occurred while creating a queue transaction event for QueueTransactionId {QueueTransactionId}.",
                queueTransactionEventDto.QueueTransactionId);
        }

        return serviceResponse;
    }

    private async Task<ServiceResponse<QueueTransactionEventDto>> CreateQueueTransactionEventCoreAsync(
        QueueTransactionEventDto queueTransactionEventDto,
        QueueTransaction queueTransaction)
    {
        var serviceResponse = new ServiceResponse<QueueTransactionEventDto>
        {
            Data = null,
            Message = "Failed to create the queue transaction event. Please try again later."
        };

        try
        {
            // Trim dto' string props
            queueTransactionEventDto = TrimDtoStringPropsUtil.TrimDtoStringProps(queueTransactionEventDto);

            // Map the DTO to the entity.
            var queueTransactionEvent = queueTransactionEventDto.Adapt<QueueTransactionEvent>();

            // Populate audit fields.
            queueTransactionEvent.CreatedByUserId = _userId;
            queueTransactionEvent.LastModifiedByUserId = _userId;

            // Persist the entity.
            await _unitOfWork.QueueTransactionEventRepo.InsertAsync(queueTransactionEvent);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError(
                    "Failed to create queue transaction event for QueueTransactionId {QueueTransactionId}.",
                    queueTransactionEventDto.QueueTransactionId);

                return serviceResponse;
            }

            // Capture the existing status before applying any event-based updates
            var previousStatus = queueTransaction.Status;

            // Apply status transition based on the queue transaction event type
            switch (queueTransactionEvent.EventType)
            {
                case QueueTransactionEventEnum.StatusChange:

                    // Update the transaction status to InProgress when a pending transaction starts processing
                    if (queueTransaction.Status == QueueTransactionStatusTypesEnum.Pending.ToString())
                    {
                        queueTransaction.Status = QueueTransactionStatusTypesEnum.InProgress.ToString();
                        // Record who opened/claimed the work item for processing.
                        queueTransaction.Assignee = _displayName;
                    }

                    break;

                case QueueTransactionEventEnum.Closed:

                    // Mark the transaction as completed when the queue transaction is closed
                    queueTransaction.Status = QueueTransactionStatusTypesEnum.Completed.ToString();

                    break;
            }

            // Persist changes only when the transaction status has been modified
            if (previousStatus != queueTransaction.Status)
            {
                _unitOfWork.QueueTransactionRepo.Update(queueTransaction);

                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError(
                        "Failed to update queue transaction status for QueueTransactionId {QueueTransactionId}.",
                        queueTransactionEventDto.QueueTransactionId);

                    return serviceResponse;
                }
            }

            // Build the successful response.
            serviceResponse.Data = queueTransactionEvent.Adapt<QueueTransactionEventDto>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queue transaction event created successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "An error occurred while creating a queue transaction event for QueueTransactionId {QueueTransactionId}.",
                queueTransactionEventDto.QueueTransactionId);
        }

        return serviceResponse;
    }

    // Updates an existing queue transaction event.
    public async Task<ServiceResponse<QueueTransactionEventDto>> UpdateQueueTransactionEventAsync(QueueTransactionEventDto queueTransactionEventDto)
    {
        // Initialize the service response with a default failure message.
        var serviceResponse = new ServiceResponse<QueueTransactionEventDto>
        {
            Data = null,
            Message = "Failed to update the queue transaction event. Please try again."
        };

        try
        {
            var tenantId = _currentTenantService.CurrentTenantId;
            // Retrieve the queue transaction event.
            var queueTransactionEvent = await _unitOfWork.QueueTransactionEventRepo
                .GetByConditionAsync(w => w.TenantId == tenantId && w.Id == queueTransactionEventDto.Id)
                .IgnoreQueryFilters()
                .Include(i => i.QueueTransaction!)
                    .ThenInclude(t => t.Queue)
                .SingleOrDefaultAsync();

            // Ensure the queue transaction event exists.
            if (queueTransactionEvent?.QueueTransaction?.Queue == null ||
                !IsQueueInRequestEnvironment(queueTransactionEvent.QueueTransaction.Queue, tenantId, _currentTenantService.CurrentEnvType))
            {
                _logger.LogWarning(
                    "Queue transaction event with ID {QueueTransactionEventId} was not found.",
                    queueTransactionEventDto.Id);

                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue transaction event not found.";
                return serviceResponse;
            }

            var runClaim = await GetRunClaimAsync();
            var access = await GetAccessAsync(queueTransactionEvent.QueueTransaction.Queue, runClaim);
            if (!access.CanEdit)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to update events for this queue.";
                return serviceResponse;
            }

            if (queueTransactionEvent.QueueTransactionId != queueTransactionEventDto.QueueTransactionId)
            {
                var targetTransaction = await _unitOfWork.QueueTransactionRepo
                    .GetByConditionAsync(w => w.TenantId == tenantId && w.Id == queueTransactionEventDto.QueueTransactionId)
                    .IgnoreQueryFilters()
                    .Include(i => i.Queue)
                    .SingleOrDefaultAsync();

                if (targetTransaction?.Queue == null ||
                    !IsQueueInRequestEnvironment(targetTransaction.Queue, tenantId, _currentTenantService.CurrentEnvType))
                {
                    serviceResponse.StatusCode = 404;
                    serviceResponse.Message = "Queue transaction not found.";
                    return serviceResponse;
                }

                var targetAccess = await GetAccessAsync(targetTransaction.Queue, runClaim);
                if (!targetAccess.CanEdit)
                {
                    serviceResponse.StatusCode = 403;
                    serviceResponse.Message = "You do not have access to update events for this queue.";
                    return serviceResponse;
                }
            }

            // Trim dto' string props
            queueTransactionEventDto = TrimDtoStringPropsUtil.TrimDtoStringProps(queueTransactionEventDto);

            // Update the entity only when values have changed.
            if (queueTransactionEvent.EventType != queueTransactionEventDto.EventType)
            {
                queueTransactionEvent.EventType = queueTransactionEventDto.EventType;
            }

            // TODO: Replace string with a strongly typed object or JSON document (e.g., JsonDocument/JsonNode) the event payload schema is finalized.
            if (queueTransactionEvent.Data != queueTransactionEventDto.Data)
            {
                queueTransactionEvent.Data = queueTransactionEventDto.Data;
            }

            if (queueTransactionEvent.QueueTransactionId != queueTransactionEventDto.QueueTransactionId)
            {
                queueTransactionEvent.QueueTransactionId = queueTransactionEventDto.QueueTransactionId;
            }

            // Update audit information.
            queueTransactionEvent.LastModifiedByUserId = _userId;
            queueTransactionEvent.LastModifiedOn = DateTimeOffset.UtcNow;

            // Persist the changes.
            _unitOfWork.QueueTransactionEventRepo.Update(queueTransactionEvent);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError(
                    "Failed to update queue transaction event {QueueTransactionEventId}.",
                    queueTransactionEventDto.Id);

                return serviceResponse;
            }

            // Build the successful response.
            serviceResponse.Data = queueTransactionEvent.Adapt<QueueTransactionEventDto>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queue transaction event updated successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "An error occurred while updating queue transaction event {QueueTransactionEventId}.",
                queueTransactionEventDto.Id);
        }

        return serviceResponse;
    }

    // Deletes a queue transaction event.
    public async Task<ServiceResponse<bool>> DeleteQueueTransactionEventAsync(Guid queueTransactionEventId)
    {
        // Initialize the service response with a default failure message.
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to delete the queue transaction event. Please try again."
        };

        try
        {
            var tenantId = _currentTenantService.CurrentTenantId;
            // Retrieve the queue transaction event to be deleted.
            var queueTransactionEvent = await _unitOfWork.QueueTransactionEventRepo
                .GetByConditionAsync(w => w.TenantId == tenantId && w.Id == queueTransactionEventId)
                .IgnoreQueryFilters()
                .Include(i => i.QueueTransaction!)
                    .ThenInclude(t => t.Queue)
                .SingleOrDefaultAsync();

            // Ensure the queue transaction event exists.
            if (queueTransactionEvent?.QueueTransaction?.Queue == null ||
                !IsQueueInRequestEnvironment(queueTransactionEvent.QueueTransaction.Queue, tenantId, _currentTenantService.CurrentEnvType))
            {
                _logger.LogWarning(
                    "Queue transaction event with ID {QueueTransactionEventId} was not found for deletion.",
                    queueTransactionEventId);

                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue transaction event not found.";
                return serviceResponse;
            }

            var access = await GetAccessAsync(queueTransactionEvent.QueueTransaction.Queue, await GetRunClaimAsync());
            if (!access.CanEdit)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to delete events for this queue.";
                return serviceResponse;
            }

            // Delete the queue transaction event.
            _unitOfWork.QueueTransactionEventRepo.Delete(queueTransactionEvent);

            // Persist the changes.
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError(
                    "Failed to delete queue transaction event {QueueTransactionEventId}.",
                    queueTransactionEventId);

                return serviceResponse;
            }

            // Build the successful response.
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queue transaction event deleted successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "An error occurred while deleting queue transaction event {QueueTransactionEventId}.",
                queueTransactionEventId);
        }

        return serviceResponse;
    }

    // Deletes multiple queue transaction events.
    public async Task<ServiceResponse<bool>> DeleteQueueTransactionEventsAsync(List<Guid> queueTransactionEventIds)
    {
        // Initialize the service response with a default failure message.
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to delete queue transaction events. Please try again."
        };

        try
        {
            var tenantId = _currentTenantService.CurrentTenantId;
            // Retrieve the queue transaction events that match the provided identifiers.
            var queueTransactionEvents = await _unitOfWork.QueueTransactionEventRepo
                .GetByConditionAsync(w => w.TenantId == tenantId && queueTransactionEventIds.Contains(w.Id))
                .IgnoreQueryFilters()
                .Include(i => i.QueueTransaction!)
                    .ThenInclude(t => t.Queue)
                .ToListAsync();

            // Ensure there are queue transaction events to delete.
            if (!queueTransactionEvents.Any())
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "No queue transaction events were found for the specified identifiers.";
                return serviceResponse;
            }

            var runClaim = await GetRunClaimAsync();
            foreach (var queueTransactionEvent in queueTransactionEvents)
            {
                if (queueTransactionEvent.QueueTransaction?.Queue == null ||
                    !IsQueueInRequestEnvironment(queueTransactionEvent.QueueTransaction.Queue, tenantId, _currentTenantService.CurrentEnvType))
                {
                    serviceResponse.StatusCode = 404;
                    serviceResponse.Message = "Queue transaction event not found.";
                    return serviceResponse;
                }

                var access = await GetAccessAsync(queueTransactionEvent.QueueTransaction.Queue, runClaim);
                if (!access.CanEdit)
                {
                    serviceResponse.StatusCode = 403;
                    serviceResponse.Message = "You do not have access to delete events for this queue.";
                    return serviceResponse;
                }
            }

            // Delete the queue transaction events.
            _unitOfWork.QueueTransactionEventRepo.Delete(queueTransactionEvents);

            // Persist the changes.
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogWarning("Failed to delete the selected queue transaction events.");
                return serviceResponse;
            }

            // Build the successful response.
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = $"{queueTransactionEvents.Count} queue transaction event(s) deleted successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while deleting queue transaction events.");
        }

        return serviceResponse;
    }
}