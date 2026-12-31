namespace WorkspaceAPIs.Services;

public class ManageTenantService : IManageTenantService
{
    private readonly ILogger<ManageTenantService> _logger;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly WorkspaceInternalDbContext _workspaceInternalDbContext;
    private readonly ITenantPurgeService _tenantPurgeService;
    private readonly Guid _userId;
    private readonly Guid _userTenantId;

    public ManageTenantService(
        ILogger<ManageTenantService> logger,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService,
        WorkspaceInternalDbContext workspaceInternalDbContext,
        ITenantPurgeService tenantPurgeService)
    {
        _logger = logger;
        _currentTenantService = currentTenantService;
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        _userTenantId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("tntid") ?? Guid.Empty.ToString());
        _workspaceInternalDbContext = workspaceInternalDbContext;
        _tenantPurgeService = tenantPurgeService;
    }

    // Deletes a tenant and all associated data from the database.
    public async Task<ServiceResponse<bool>> DeleteTenantAsync()
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete tenant records. Please try again later.", 500);

        try
        {
            // Check if the user's (requester) tenant ID is the same as the tenant ID to delete If the user tries to delete their own tenant, we prevent it.
            if (_currentTenantService.CurrentTenantId == _userTenantId)
            {
                _logger.LogWarning("Attempt to delete user's own tenant. TenantId: {TenantId}. Operation is not allowed.", _userTenantId);
                return serviceResponse.Update("You cannot delete your own tenant.", 409);
            }

            // Fetch tenant ID from current tenant service (set via passing tenantId in the header), which should be used for deletion
            var tenantIdToBeDeleted = _currentTenantService.CurrentTenantId;
            var purgeResponse = await _tenantPurgeService.PurgeTenantAsync(tenantIdToBeDeleted, _userId);
            if (!purgeResponse.Data)
                return serviceResponse.Update(purgeResponse.Message, purgeResponse.StatusCode);

            return serviceResponse.Update("Tenant and associated data have been deleted successfully.", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while attempting to delete tenant with ID {TenantId}", _currentTenantService.CurrentTenantId);
            return serviceResponse;
        }
    }

    // Retrieves aggregated job metrics (execution time + published agents count) grouped by TenantId
    public async Task<ServiceResponse<IEnumerable<TenantTableSummaryDto>>> GetTenantJobSummaryAsync(DateTimeOffset? startDate, DateTimeOffset? endDate)
    {
        // Initialize default failure response
        var serviceResponse = new ServiceResponse<IEnumerable<TenantTableSummaryDto>>
        {
            Data = null,
            Message = "Failed to retrieve tenant job summary. Please try again later."
        };

        try
        {
            // If no date range is provided, default to last 1 month (UTC)
            if (!startDate.HasValue || !endDate.HasValue)
            {
                startDate = DateTime.UtcNow.Date.AddMonths(-1);
                endDate = DateTime.UtcNow.Date;
            }

            // Fetch and aggregate job execution time per tenant
            var tenantExecutionData = await _workspaceInternalDbContext.Jobs
                .Where(w =>
                    w.EndTime != null &&
                    w.CreatedOn >= startDate &&
                    w.CreatedOn < endDate
                )
                .GroupBy(g => g.TenantId)
                .Select(s => new
                {
                    TenantId = s.Key,
                    TotalJobs = s.Count(),
                    ExecutionTime = s.Sum(sm =>
                        sm.EndTime != null && sm.StartTime != null
                            ? (sm.EndTime.Value - sm.StartTime.Value).TotalSeconds
                            : 0
                    )
                })
                .ToListAsync();

            // Fetch and count published agents per tenant
            var tenantPublishAgentData = await _workspaceInternalDbContext.FlowVersions
                .Where(w =>
                    w.IsPublished &&
                    w.LastModifiedOn >= startDate &&
                    w.LastModifiedOn < endDate
                )
                .GroupBy(g => g.TenantId)
                .Select(s => new
                {
                    TenantId = s.Key,
                    PublishAgentCount = s.Count()
                })
                .ToListAsync();

            // Build unified tenant list (union of both datasets)
            // NOTE: Only includes tenants with activity
            var executionTenantIds = tenantExecutionData.Select(x => x.TenantId);
            var publishTenantIds = tenantPublishAgentData.Select(x => x.TenantId);

            var tenantIds = executionTenantIds
                .Concat(publishTenantIds)
                .Distinct()
                .ToList();

            // Merge execution data with published agent counts
            var tenantSummaries = tenantIds
                .Select(tenantId =>
                {
                    var execution = tenantExecutionData
                        .FirstOrDefault(x => x.TenantId == tenantId);

                    var published = tenantPublishAgentData
                        .FirstOrDefault(x => x.TenantId == tenantId);

                    return new TenantTableSummaryDto
                    {
                        TenantId = tenantId,
                        TotalJobs = execution?.TotalJobs ?? 0,
                        ExecutionTime = execution?.ExecutionTime ?? 0,
                        PublishAgent = published?.PublishAgentCount ?? 0
                    };
                })
                .ToList();

            // Populate success response
            serviceResponse.Data = tenantSummaries;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Tenant job summary retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError("Error retrieving tenant job summary: {ErrorDetails}", ex.ToString());
        }

        return serviceResponse;
    }

    // Retrieves the list of published agents for a specific tenant along with usage metrics
    // (credits consumed and daily average runtime over the last 30 days).
    public async Task<ServiceResponse<IEnumerable<TenantPublishedAgentDto>>> GetTenantPublishedAgentsAsync(Guid tenantId)
    {
        // Initialize default failure response
        var serviceResponse = new ServiceResponse<IEnumerable<TenantPublishedAgentDto>>
        {
            Data = null,
            Message = "Failed to retrieve published agents for the tenant. Please try again later."
        };

        try
        {
            // Last 30 days window (from today in UTC)
            var startDate = DateTime.UtcNow.Date.AddDays(-29);
            var endDate = DateTime.UtcNow.Date.AddDays(1);

            // Fetch published, non-archived flow versions for the tenant (across all spaces).
            var publishedAgents = await _workspaceInternalDbContext.FlowVersions
                .Where(w =>
                    w.TenantId == tenantId &&
                    w.IsPublished &&
                    !w.IsArchived)
                .Include(i => i.Flow)
                .AsNoTracking()
                .ToListAsync();

            // Fetch job usage metrics for the tenant within the last 30 days, grouped by flow version.
            var jobUsage = await _workspaceInternalDbContext.Jobs
                .Where(w =>
                    w.TenantId == tenantId &&
                    w.FlowVersionId != Guid.Empty &&
                    w.CreatedOn >= startDate &&
                    w.CreatedOn < endDate)
                .GroupBy(g => g.FlowVersionId)
                .Select(s => new
                {
                    FlowVersionId = s.Key,
                    TotalCredits = s.Sum(sm => (double?)sm.CreditsConsumed) ?? 0,
                    TotalRuntime = s.Sum(sm =>
                        sm.EndTime != null && sm.StartTime != null
                            ? (sm.EndTime.Value - sm.StartTime.Value).TotalSeconds
                            : 0),
                    JobCount = s.Count()
                })
                .ToListAsync();

            // Build the DTO list
            var agentDtos = publishedAgents
                .Select(agent =>
                {
                    var usage = jobUsage.FirstOrDefault(x => x.FlowVersionId == agent.Id);

                    // Daily averages over the last 30 days (credits consumed and runtime)
                    var dailyAverageCredits = usage?.TotalCredits > 0
                        ? usage.TotalCredits / 30
                        : 0;
                    var dailyAverageRuntime = usage?.TotalRuntime > 0
                        ? usage.TotalRuntime / 30
                        : 0;

                    return new TenantPublishedAgentDto
                    {
                        Id = agent.Id,
                        RefId = agent.FlowId,
                        Name = agent.Flow?.Name,
                        VersionNumber = agent.VersionNumber,
                        PublishedOn = agent.LastModifiedOn,
                        DailyAverageCredits = dailyAverageCredits,
                        DailyAverageRuntime = dailyAverageRuntime,
                        FixedCredits = agent.FixedCredits
                    };
                })
                .OrderByDescending(o => o.PublishedOn)
                .ToList();

            // Populate success response
            serviceResponse.Data = agentDtos;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Published agents retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError("Error retrieving published agents for tenant {TenantId}: {ErrorDetails}", tenantId, ex.ToString());
        }

        return serviceResponse;
    }

    // Sets the fixed credits limit for a published agent (flow version).
    public async Task<ServiceResponse<bool>> SetFixedCreditsAsync(Guid flowVersionId, double? fixedCredits)
    {
        // Initialize default failure response
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to set fixed credits. Please try again later."
        };

        try
        {
            // Fetch the flow version by ID (scoped to the current tenant via query filters)
            var flowVersion = await _workspaceInternalDbContext.FlowVersions
                .FirstOrDefaultAsync(w => w.Id == flowVersionId);

            if (flowVersion == null)
            {
                serviceResponse.Message = "Agent not found.";
                return serviceResponse;
            }

            // Update the fixed credits limit
            flowVersion.FixedCredits = fixedCredits;
            flowVersion.LastModifiedOn = DateTimeOffset.UtcNow;

            _workspaceInternalDbContext.FlowVersions.Update(flowVersion);
            await _workspaceInternalDbContext.SaveChangesAsync();

            // Populate success response
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = fixedCredits.HasValue
                ? $"Fixed credits set to {fixedCredits.Value}."
                : "Fixed credits limit cleared.";
        }
        catch (Exception ex)
        {
            _logger.LogError("Error setting fixed credits for agent {FlowVersionId}: {ErrorDetails}", flowVersionId, ex.ToString());
        }

        return serviceResponse;
    }
}
