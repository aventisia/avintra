namespace WorkspaceAPIs.Services;

public class QueueUserService : IQueueUserService
{
    private readonly ILogger<QueueUserService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IResourceFlowAccessService _resourceFlowAccessService;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly IHttpContextAccessor _httpContextAccessor;
    private readonly Guid _userId;

    public QueueUserService(
        ILogger<QueueUserService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        IResourceFlowAccessService resourceFlowAccessService,
        ICurrentTenantService currentTenantService,
        EnvironmentConfig environmentConfig)
    {
        // Extract the user ID from the HTTP context. Default to Guid.Empty if the user is not found.
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());

        _logger = logger;
        _unitOfWork = unitOfWork;
        _httpContextAccessor = httpContextAccessor;
        _resourceFlowAccessService = resourceFlowAccessService;
        _currentTenantService = currentTenantService;
        _environmentConfig = environmentConfig;
    }

    private Task<QueueAccessInfo> GetAccessAsync(Queue queue)
        => QueueAccessHelpers.GetAccessAsync(
            queue,
            _userId,
            _unitOfWork,
            _currentTenantService.CurrentTenantId,
            _currentTenantService.CurrentSpaceId,
            _httpContextAccessor.HttpContext,
            _environmentConfig);

    private Task<Queue?> ResolveQueueAsync(Guid queueId)
        => QueueAccessHelpers.ResolveQueueByIdAsync(
            _unitOfWork,
            queueId,
            _currentTenantService.CurrentTenantId,
            _currentTenantService.CurrentEnvType);

    // Retrieves the queues that the user is associated with
    public async Task<ServiceResponse<IEnumerable<QueuesTableDto>>> GetMyQueuesAsync(DateTimeOffset? from = null, DateTimeOffset? to = null)
    {
        // Initialize the response with a default failure message
        var serviceResponse = new ServiceResponse<IEnumerable<QueuesTableDto>>
        {
            Data = null,
            Message = "Failed to retrieve your queues. Please try again later."
        };

        try
        {
            // A user can be associated with a queue in two ways:
            //   1. A legacy QueueUser record (created when the queue is created or
            //      via the older "assign users" flow).
            //   2. A ResourceUserAccess record (created by the "Share" feature).
            // The Assist > Queues screen must show queues from BOTH sources, otherwise
            // users assigned via Share won't see the queue. The Queue entity's global
            // space query filter still applies, so only queues in the currently
            // selected space are returned.
            var sharedQueueIds = await _unitOfWork.ResourceUserAccessRepo
                .GetByConditionAsync(w =>
                    w.UserId == _userId &&
                    w.ResourceType == ResourceTypeEnum.Queue)
                .Select(s => s.ResourceId)
                .ToListAsync();

            var queues = await _unitOfWork.QueueRepo
                .GetByConditionAsync(w =>
                    w.EnvType == ConfigureEnvironmentType.Prod &&
                    w.Type == QueueTypesEnum.User &&
                    (
                        (w.QueueUsers != null && w.QueueUsers.Any(a => a.UserId == _userId)) ||
                        sharedQueueIds.Contains(w.Id)
                    ))
                .Include(i => i.QueueTransactions)
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .ToListAsync();

            // Map to DTOs, then override the completed count and average processing
            // time to reflect only items closed within the requested date range.
            var queueDtoList = queues.Adapt<List<QueuesTableDto>>();
            await PopulateAgentNamesAsync(queueDtoList);

            // Normalize the range to whole days (UTC). When not provided, default
            // to today. The frontend sends full timestamps, so we snap `from` to
            // the start of its day and `to` to the end of its day.
            var rangeFrom = (from ?? DateTimeOffset.UtcNow).Date;
            var rangeTo = (to ?? DateTimeOffset.UtcNow).Date.AddDays(1).AddTicks(-1);

            foreach (var dto in queueDtoList)
            {
                // Remove array-typed fields from the schema before returning to the client:
                // array/list values are stripped from the payload (see QueueWorkItemService),
                // so the schema should not advertise properties the client can never receive.
                dto.InputSchema = dto.InputSchema?
                    .Where(f => !string.Equals(f.Type, "Array", StringComparison.OrdinalIgnoreCase))
                    .ToList();

                var queue = queues.FirstOrDefault(q => q.Id == dto.Id);
                if (queue?.QueueTransactions == null) continue;

                // A "closed" item is one that is no longer active: Completed, Failed,
                // or any disposition status (e.g. Approved, Contracted, Meetings).
                var closedInRange = queue.QueueTransactions
                    .Where(c =>
                        c.Status != QueueTransactionStatusTypesEnum.Pending.ToString() &&
                        c.Status != QueueTransactionStatusTypesEnum.InProgress.ToString() &&
                        c.LastModifiedOn >= rangeFrom &&
                        c.LastModifiedOn <= rangeTo)
                    .ToList();

                dto.Completed = closedInRange.Count;
                dto.AverageProcessingTimeSeconds = closedInRange.Count > 0
                    ? closedInRange.Average(c => (c.LastModifiedOn - c.CreatedOn).TotalSeconds)
                    : 0;
            }

            // On successful retrieval of queue users
            serviceResponse.Data = queueDtoList;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queues retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError($"An error occurred while retrieving your queues for User ID: {_userId}. Exception: {ex.Message}");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Retrieves the Agent-type queues that the user has access to.
    // A user can access an agent queue via a legacy QueueUser record or a
    // ResourceUserAccess record, mirroring GetMyQueuesAsync but for Agent queues.
    public async Task<ServiceResponse<IEnumerable<QueuesTableDto>>> GetMyAgentQueuesAsync(DateTimeOffset? from = null, DateTimeOffset? to = null)
    {
        // Initialize the response with a default failure message
        var serviceResponse = new ServiceResponse<IEnumerable<QueuesTableDto>>
        {
            Data = null,
            Message = "Failed to retrieve your agent queues. Please try again later."
        };

        try
        {
            // A user can be associated with an agent queue in the same two ways
            // as user queues: a legacy QueueUser record or a ResourceUserAccess record.
            var sharedQueueIds = await _unitOfWork.ResourceUserAccessRepo
                .GetByConditionAsync(w =>
                    w.UserId == _userId &&
                    w.ResourceType == ResourceTypeEnum.Queue)
                .Select(s => s.ResourceId)
                .ToListAsync();

            var queues = await _unitOfWork.QueueRepo
                .GetByConditionAsync(w =>
                    w.EnvType == ConfigureEnvironmentType.Prod &&
                    w.Type == QueueTypesEnum.Agent &&
                    (
                        (w.QueueUsers != null && w.QueueUsers.Any(a => a.UserId == _userId)) ||
                        sharedQueueIds.Contains(w.Id)
                    ))
                .Include(i => i.QueueTransactions)
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .ToListAsync();

            // Map to DTOs, then override the completed count and average processing
            // time to reflect only items closed within the requested date range.
            var queueDtoList = queues.Adapt<List<QueuesTableDto>>();
            await PopulateAgentNamesAsync(queueDtoList);

            // Normalize the range to whole days (UTC). When not provided, default
            // to today. The frontend sends full timestamps, so we snap `from` to
            // the start of its day and `to` to the end of its day.
            var rangeFrom = (from ?? DateTimeOffset.UtcNow).Date;
            var rangeTo = (to ?? DateTimeOffset.UtcNow).Date.AddDays(1).AddTicks(-1);

            foreach (var dto in queueDtoList)
            {
                // Remove array-typed fields from the schema before returning to the client:
                // array/list values are stripped from the payload (see QueueWorkItemService),
                // so the schema should not advertise properties the client can never receive.
                dto.InputSchema = dto.InputSchema?
                    .Where(f => !string.Equals(f.Type, "Array", StringComparison.OrdinalIgnoreCase))
                    .ToList();

                var queue = queues.FirstOrDefault(q => q.Id == dto.Id);
                if (queue?.QueueTransactions == null) continue;

                // A "closed" item is one that is no longer active: Completed, Failed,
                // or any disposition status (e.g. Approved, Contracted, Meetings).
                var closedInRange = queue.QueueTransactions
                    .Where(c =>
                        c.Status != QueueTransactionStatusTypesEnum.Pending.ToString() &&
                        c.Status != QueueTransactionStatusTypesEnum.InProgress.ToString() &&
                        c.LastModifiedOn >= rangeFrom &&
                        c.LastModifiedOn <= rangeTo)
                    .ToList();

                dto.Completed = closedInRange.Count;
                dto.AverageProcessingTimeSeconds = closedInRange.Count > 0
                    ? closedInRange.Average(c => (c.LastModifiedOn - c.CreatedOn).TotalSeconds)
                    : 0;
            }

            // On successful retrieval
            serviceResponse.Data = queueDtoList;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Agent queues retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError($"An error occurred while retrieving your agent queues for User ID: {_userId}. Exception: {ex.Message}");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Fetches all queue users for a specific Queue
    public async Task<ServiceResponse<IEnumerable<QueueUserDto>>> GetQueueUsersAsync(Guid queueId)
    {
        // Initialize serviceResponse with failed response
        var serviceResponse = new ServiceResponse<IEnumerable<QueueUserDto>>
        {
            Data = null,
            Message = "Failed to retrieve queue users. Please try again."
        };

        try
        {
            var queue = await ResolveQueueAsync(queueId);
            if (queue == null)
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue not found.";
                return serviceResponse;
            }

            var access = await GetAccessAsync(queue);
            if (!access.CanEdit)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to view queue members.";
                return serviceResponse;
            }

            // Attempt to fetch queue users by queueId and order by creation date
            var queueUsers = await _unitOfWork.QueueUserRepo
                .GetByConditionAsync(w => w.TenantId == _currentTenantService.CurrentTenantId && w.QueueId == queueId)
                .OrderByDescending(q => q.CreatedOn)
                .Include(i => i.Queue)
                .Include(i => i.User)
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .ProjectToType<QueueUserDto>()
                .ToListAsync();

            // Successfully retrieved queue users
            serviceResponse.Data = queueUsers;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queue users retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError($"Error retrieving queue users for Queue ID: {queueId}. Exception: {ex.Message}");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Fetch a specific queue user by their ID
    public async Task<ServiceResponse<QueueUserDto>> GetQueueUserByIdAsync(Guid queueUserId)
    {
        // Initialize serviceResponse with failed response
        var serviceResponse = new ServiceResponse<QueueUserDto>
        {
            Data = null,
            Message = "Failed to retrieve the queue user. Please try again."
        };

        try
        {
            // Attempt to fetch queue user by ID
            var queueUser = await _unitOfWork.QueueUserRepo
                .GetByConditionAsync(w =>
                    w.TenantId == _currentTenantService.CurrentTenantId &&
                    w.Id == queueUserId)
                .IgnoreQueryFilters()
                .Include(i => i.Queue)
                .Include(i => i.User)
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .SingleOrDefaultAsync();

            if (queueUser == null)
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue user not found.";
                return serviceResponse;
            }

            var queue = await ResolveQueueAsync(queueUser.QueueId);
            if (queue == null)
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue not found.";
                return serviceResponse;
            }

            var access = await GetAccessAsync(queue);
            if (!access.CanEdit)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to view queue members.";
                return serviceResponse;
            }

            // Successfully retrieved the queue user
            serviceResponse.Data = queueUser.Adapt<QueueUserDto>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queue user retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError($"Error retrieving queue user with ID: {queueUserId}. Exception: {ex.Message}");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Insert a new queue user for a Queue
    public async Task<ServiceResponse<QueueUserDto>> InsertQueueUserAsync(QueueUserDto queueUserDto)
    {
        // Initialize serviceResponse with failed response
        var serviceResponse = new ServiceResponse<QueueUserDto>
        {
            Data = null,
            Message = "Failed to add the queue user. Please try again."
        };

        try
        {
            var queue = await ResolveQueueAsync(queueUserDto.QueueId);
            if (queue == null)
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue not found.";
                return serviceResponse;
            }

            var access = await GetAccessAsync(queue);
            if (!access.CanEdit)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to manage queue members.";
                return serviceResponse;
            }

            if (queueUserDto.UserId == _userId)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You cannot add yourself to a queue.";
                return serviceResponse;
            }

            var targetUserExists = await _unitOfWork.WorkspaceUserRepo
                .GetByConditionAsync(w =>
                    w.TenantId == _currentTenantService.CurrentTenantId &&
                    w.Id == queueUserDto.UserId)
                .AnyAsync();

            if (!targetUserExists)
            {
                serviceResponse.StatusCode = 400;
                serviceResponse.Message = "The specified user does not exist.";
                return serviceResponse;
            }

            // Check if the queue user already exists for the same queue and user
            var existingQueueUser = await _unitOfWork.QueueUserRepo
                .GetByConditionAsync(w =>
                    w.TenantId == _currentTenantService.CurrentTenantId &&
                    w.QueueId == queueUserDto.QueueId &&
                    w.UserId == queueUserDto.UserId
                )
                .FirstOrDefaultAsync();

            if (existingQueueUser != null)
            {
                // If the queue user exists, return a conflict response
                serviceResponse.StatusCode = 409;
                serviceResponse.Message = "This user is already associated with this queue.";
                return serviceResponse;
            }

            // Trim string properties in the DTO to avoid unexpected characters or whitespace
            queueUserDto = TrimDtoStringPropsUtil.TrimDtoStringProps(queueUserDto);

            // Map the DTO to a QueueUser entity and set user-related properties
            var newQueueUser = queueUserDto.Adapt<QueueUser>();
            newQueueUser.TenantId = _currentTenantService.CurrentTenantId;
            newQueueUser.CreatedByUserId = _userId;
            newQueueUser.LastModifiedByUserId = _userId;

            // Insert the new queue user into the repository
            await _unitOfWork.QueueUserRepo.InsertAsync(newQueueUser);

            // Ensure changes are saved
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            // Return the created queue user in the response
            serviceResponse.Data = newQueueUser.Adapt<QueueUserDto>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queue user created successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError($"Error creating queue user for User ID: {queueUserDto.UserId} and Queue ID: {queueUserDto.QueueId}. Exception: {ex.Message}");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Update an existing queue user 
    public async Task<ServiceResponse<QueueUserDto>> UpdateQueueUserAsync(QueueUserDto queueUserDto)
    {
        // Initialize serviceResponse with failed response
        var serviceResponse = new ServiceResponse<QueueUserDto>
        {
            Data = null,
            Message = "Failed to update the queue user. Please try again."
        };

        try
        {
            // Fetch the existing queue user to be updated
            var queueUser = await _unitOfWork.QueueUserRepo
                .GetByConditionAsync(q =>
                    q.TenantId == _currentTenantService.CurrentTenantId &&
                    q.Id == queueUserDto.Id)
                .IgnoreQueryFilters()
                .SingleOrDefaultAsync();

            if (queueUser == null)
            {
                // If the queue user doesn't exist, return an error message
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "queue user does not exist.";
                return serviceResponse;
            }

            var queue = await ResolveQueueAsync(queueUser.QueueId);
            if (queue == null)
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue not found.";
                return serviceResponse;
            }

            var access = await GetAccessAsync(queue);
            if (!access.CanEdit)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to manage queue members.";
                return serviceResponse;
            }

            if (queueUserDto.QueueId != queueUser.QueueId)
            {
                serviceResponse.StatusCode = 400;
                serviceResponse.Message = "Queue user cannot be moved to another queue.";
                return serviceResponse;
            }

            if (queueUserDto.UserId != queueUser.UserId && queueUserDto.UserId == _userId)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You cannot add yourself to a queue.";
                return serviceResponse;
            }

            if (queueUserDto.UserId != queueUser.UserId)
            {
                var targetUserExists = await _unitOfWork.WorkspaceUserRepo
                    .GetByConditionAsync(w =>
                        w.TenantId == _currentTenantService.CurrentTenantId &&
                        w.Id == queueUserDto.UserId)
                    .AnyAsync();

                if (!targetUserExists)
                {
                    serviceResponse.StatusCode = 400;
                    serviceResponse.Message = "The specified user does not exist.";
                    return serviceResponse;
                }

                var duplicateMembership = await _unitOfWork.QueueUserRepo
                    .GetByConditionAsync(w =>
                        w.TenantId == _currentTenantService.CurrentTenantId &&
                        w.QueueId == queueUser.QueueId &&
                        w.UserId == queueUserDto.UserId &&
                        w.Id != queueUser.Id)
                    .AnyAsync();

                if (duplicateMembership)
                {
                    serviceResponse.StatusCode = 409;
                    serviceResponse.Message = "This user is already associated with this queue.";
                    return serviceResponse;
                }
            }

            // Update the properties from the DTO
            queueUserDto.Adapt(queueUser);
            queueUser.QueueId = queue.Id;
            queueUser.LastModifiedByUserId = _userId;
            queueUser.LastModifiedOn = DateTimeOffset.UtcNow;

            // Update the queue user in the repository
            _unitOfWork.QueueUserRepo.Update(queueUser);

            // Ensure changes are saved successfully
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            // Return the updated queue user in the response
            serviceResponse.Data = queueUser.Adapt<QueueUserDto>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Queue user updated successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError($"Error updating queue user with ID: {queueUserDto.Id}. Exception: {ex.Message}");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Delete a queue user by their ID
    public async Task<ServiceResponse<bool>> DeleteQueueUserAsync(Guid queueUserId)
    {
        // Initialize serviceResponse with failed response
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to remove the queue user. Please try again."
        };

        try
        {
            // Fetch the queue user to be removed
            var queueUser = await _unitOfWork.QueueUserRepo
                .GetByConditionAsync(q =>
                    q.TenantId == _currentTenantService.CurrentTenantId &&
                    q.Id == queueUserId)
                .IgnoreQueryFilters()
                .SingleOrDefaultAsync();

            if (queueUser == null)
            {
                // If the queue user doesn't exist, return an error message
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "queue user does not exist.";
                return serviceResponse;
            }

            var queue = await ResolveQueueAsync(queueUser.QueueId);
            if (queue == null)
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue not found.";
                return serviceResponse;
            }

            var access = await GetAccessAsync(queue);
            if (!access.CanEdit)
            {
                serviceResponse.StatusCode = 403;
                serviceResponse.Message = "You do not have access to manage queue members.";
                return serviceResponse;
            }

            // Delete the queue user from the repository
            _unitOfWork.QueueUserRepo.Delete(queueUser);

            // Ensure changes are saved
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            // Return success message
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "queue user removed successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError($"Error removing queue user with ID: {queueUserId}. Exception: {ex.Message}");
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Delete multiple queue users by their IDs
    public async Task<ServiceResponse<bool>> DeleteQueueUsersAsync(IEnumerable<Guid> queueUserIds)
    {
        // Initialize serviceResponse with failed response
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to remove the queue users. Please try again."
        };

        try
        {
            // Fetch the queue users to be removed
            var queueUsers = await _unitOfWork.QueueUserRepo
                .GetByConditionAsync(q =>
                    q.TenantId == _currentTenantService.CurrentTenantId &&
                    queueUserIds.Contains(q.Id))
                .IgnoreQueryFilters()
                .ToListAsync();

            if (queueUsers.Count == 0)
            {
                // If no queue users are found, return an error message
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Queue users do not exist.";
                return serviceResponse;
            }

            foreach (var queueUser in queueUsers)
            {
                var queue = await ResolveQueueAsync(queueUser.QueueId);
                if (queue == null)
                {
                    serviceResponse.StatusCode = 404;
                    serviceResponse.Message = "Queue not found.";
                    return serviceResponse;
                }

                var access = await GetAccessAsync(queue);
                if (!access.CanEdit)
                {
                    serviceResponse.StatusCode = 403;
                    serviceResponse.Message = "You do not have access to manage queue members.";
                    return serviceResponse;
                }
            }

            // Delete the queue users from the repository
            _unitOfWork.QueueUserRepo.Delete(queueUsers);

            // Ensure changes are saved successfully
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            // Return a success message with the count of removed users
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = $"{queueUserIds.Count()} queue users removed successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError($"Error removing queue users. Exception: {ex.Message}");
            return serviceResponse;
        }

        return serviceResponse;
    }

    private async Task PopulateAgentNamesAsync(List<QueuesTableDto> queueDtoList)
    {
        var agentNamesByQueue = await _resourceFlowAccessService.GetAssignedFlowNamesAsync(
            ResourceTypeEnum.Queue,
            queueDtoList.Select(queue => queue.Id));
        queueDtoList.ForEach(queue =>
            queue.AgentsNames = agentNamesByQueue.GetValueOrDefault(queue.Id) ?? new List<string>());
    }
}
