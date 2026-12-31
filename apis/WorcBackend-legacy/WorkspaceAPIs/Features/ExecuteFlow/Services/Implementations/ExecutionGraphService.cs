using ExecutorLibrary.Helpers;

namespace WorkspaceAPIs.Services;

using AspNetToolkit.Services;

public class ExecutionGraphService : IExecutionGraphService
{
    private readonly ILogger<ExecutionGraphService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IResourceFlowAccessService _resourceFlowAccessService;
    private readonly IHttpContextAccessor _httpContextAccessor;
    private readonly EnvironmentConfig _environmentConfig;

    public ExecutionGraphService(
        ILogger<ExecutionGraphService> logger,
        IUnitOfWork unitOfWork,
        ICurrentTenantService currentTenantService,
        IResourceFlowAccessService resourceFlowAccessService,
        IHttpContextAccessor httpContextAccessor,
        EnvironmentConfig environmentConfig)
    {
        _logger = logger;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _resourceFlowAccessService = resourceFlowAccessService;
        _httpContextAccessor = httpContextAccessor;
        _environmentConfig = environmentConfig;
    }

    public async Task<ServiceResponse<ExecutionGraphDto>> GetExecutionGraphAsync(Guid jobId)
    {
        var serviceResponse = new ServiceResponse<ExecutionGraphDto>
        {
            Data = null,
            Message = "Failed to fetch execution graph. Please try again.",
        };

        try
        {
            var currentTenantId = _currentTenantService.CurrentTenantId;

            // Ignore the global space filter: the runner authenticates without space
            // context, so a space-scoped job would be invisible. TenantId is checked
            // explicitly above.
            var job = await _unitOfWork.JobRepo
                .GetByConditionAsync(j => j.Id == jobId && j.TenantId == currentTenantId)
                .IgnoreQueryFilters()
                .Include(i => i.FlowVersion)
                    .ThenInclude(fv => fv.Flow)
                .SingleOrDefaultAsync();

            if (job is null || !await CanCallerAccessJobAsync(job))
            {
                serviceResponse.StatusCode = 404;
                serviceResponse.Message = "Job not found.";
                return serviceResponse;
            }

            var flowVersion = job.FlowVersion;
            if (flowVersion is null)
            {
                serviceResponse.Message = "Flow version not found for the job.";
                return serviceResponse;
            }

            var resourceAccess = await _resourceFlowAccessService.ValidateRunResourceAccessAsync(
                job.TenantId,
                flowVersion.IsPublished ? ConfigureEnvironmentType.Prod : ConfigureEnvironmentType.Dev,
                flowVersion.Flow?.SpaceId,
                flowVersion.FlowId,
                flowVersion.Id,
                flowVersion.ReactFlowObject);
            if (resourceAccess.Data != true)
            {
                var denialMessage = resourceAccess.Message ?? "This flow is not assigned to a restricted resource.";
                if (resourceAccess.StatusCode == 403)
                {
                    await RecordRunDenialAsync(job, denialMessage);
                }
                serviceResponse.Message = denialMessage;
                serviceResponse.StatusCode = resourceAccess.StatusCode;
                return serviceResponse;
            }

            var reactFlowObject = VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(flowVersion.ReactFlowObject) ?? "{}";

            var subFlows = await CollectSubFlowGraphsAsync(job.TenantId, flowVersion, reactFlowObject);

            var dto = new ExecutionGraphDto
            {
                JobId = job.Id,
                TenantId = job.TenantId,
                SpaceId = flowVersion.Flow?.SpaceId,
                FlowVersionId = flowVersion.Id,
                FlowName = flowVersion.Flow?.Name ?? string.Empty,
                InputArgumentsJson = job.InputArgumentsJson,
                ReactFlowObject = reactFlowObject,
                InputOutputObject = flowVersion.InputOutputObject,
                SubFlows = subFlows,
                RunClaim = QueueRunClaimHelper.CreateClaim(
                    _environmentConfig,
                    job.TenantId,
                    job.Id,
                    flowVersion.FlowId,
                    flowVersion.Id,
                    flowVersion.Settings),
                // Published agents run against production resources; unpublished/draft flows run
                // against development resources.
                EnvType = flowVersion.IsPublished ? "prod" : "dev",
            };

            serviceResponse.Data = dto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Execution graph fetched successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch execution graph for job {JobId}", jobId);
            return serviceResponse;
        }

        return serviceResponse;
    }

    private async Task RecordRunDenialAsync(Job job, string message)
    {
        try
        {
            // IMPORTANT NOTE: the desktop runner surfaces a rejected graph fetch as a generic
            // HTTP failure, so the denial is recorded here to keep the Failed job's message.
            job.Status = JobStatusEnum.Failed;
            job.EndTime = DateTimeOffset.UtcNow;
            job.Remark = message;
            await _unitOfWork.SaveAsync();
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to record the resource access denial for job {JobId}.", job.Id);
        }
    }

    private async Task<bool> CanCallerAccessJobAsync(Job job)
    {
        var user = _httpContextAccessor.HttpContext?.User;
        if (user?.Identity?.IsAuthenticated != true)
        {
            return false;
        }

        if (MachineIdentityClaims.TryGetMachineId(user, out var machineId))
        {
            if (job.MachineId == machineId)
            {
                return true;
            }

            if (job.Status != JobStatusEnum.Created || (job.MachineId.HasValue && job.MachineId.Value != Guid.Empty))
            {
                return false;
            }

            // IMPORTANT NOTE: hub dispatch persists MachineId after sending the command, so a machine mapped to the flow may fetch the fresh job it was just handed.
            return await _unitOfWork.Machine_FlowVersionRepo
                .GetByConditionAsync(w => w.MachineId == machineId && w.FlowVersionId == job.FlowVersionId && w.TenantId == job.TenantId)
                .AnyAsync();
        }

        return MachineIdentityClaims.TryGetUserId(user, out var userId) && job.RefId == userId;
    }

    private async Task<List<SubFlowGraphDto>> CollectSubFlowGraphsAsync(Guid tenantId, FlowVersion flowVersion, string reactFlowObject)
    {
        var rootGraph = ReactFlowHelper.Parse(reactFlowObject);
        if (rootGraph is null)
        {
            return [];
        }

        var subFlowVersions = await ResourceFlowAccessHelpers.CollectAccessibleSubFlowVersionsAsync(
            _unitOfWork,
            tenantId,
            flowVersion,
            rootGraph);

        return subFlowVersions
            .Where(sf => !string.IsNullOrWhiteSpace(sf.ReactFlowObject))
            .Select(sf => new SubFlowGraphDto
            {
                FlowVersionId = sf.Id,
                ReactFlowObject = VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(sf.ReactFlowObject) ?? "{}",
                InputOutputObject = sf.InputOutputObject,
            })
            .ToList();
    }
}
