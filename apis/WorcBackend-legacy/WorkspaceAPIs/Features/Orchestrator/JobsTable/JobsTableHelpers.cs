namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Provides helper methods for the Jobs Table feature.
/// </summary>
public static class JobsTableHelpers
{
    /// <summary>
    /// Resolves the date range for job queries based on optional start and end date filters.
    /// If both dates are null, defaults to the last 7 days.
    /// </summary>
    /// <param name="startDate">The optional start date filter.</param>
    /// <param name="endDate">The optional end date filter.</param>
    /// <returns>A tuple containing the resolved start and end dates.</returns>
    public static (DateTimeOffset StartDate, DateTimeOffset EndDate) ResolveDateRange(
        DateTimeOffset? startDate,
        DateTimeOffset? endDate)
    {
        var end = endDate ?? DateTimeOffset.UtcNow.Date;
        var start = startDate ?? end.Date.AddDays(-6);
        return (start, end);
    }

    public static JsonDocument? ParseJsonOrNull(string? json)
    {
        if (string.IsNullOrWhiteSpace(json)) return null;
        try { return JsonDocument.Parse(json); }
        catch { return null; }
    }

    private const string RunnerVersionMarker = " (v";

    /// <summary>
    /// Combines a machine name with its runner version for the job execution location.
    /// </summary>
    public static string BuildMachineExecutionLocation(string machineName, string? runnerVersion)
    {
        if (string.IsNullOrWhiteSpace(runnerVersion))
            return machineName;

        var normalizedVersion = runnerVersion.Trim();
        if (normalizedVersion.StartsWith("v", StringComparison.OrdinalIgnoreCase))
            normalizedVersion = normalizedVersion[1..];

        return string.IsNullOrWhiteSpace(normalizedVersion)
            ? machineName
            : $"{machineName}{RunnerVersionMarker}{normalizedVersion})";
    }

    /// <summary>
    /// Returns the machine name from a job execution location that may carry a runner version suffix.
    /// </summary>
    public static string? GetMachineNameFromExecutionLocation(string? executionLocation)
    {
        if (string.IsNullOrWhiteSpace(executionLocation))
            return executionLocation;

        var trimmed = executionLocation.Trim();
        return HasMachineExecutionLocationVersion(trimmed)
            ? trimmed[..trimmed.LastIndexOf(RunnerVersionMarker, StringComparison.Ordinal)]
            : trimmed;
    }

    /// <summary>
    /// Returns true when an execution location carries a runner version suffix.
    /// </summary>
    public static bool HasMachineExecutionLocationVersion(string? executionLocation)
    {
        if (string.IsNullOrWhiteSpace(executionLocation))
            return false;

        var trimmed = executionLocation.Trim();
        return trimmed.EndsWith(')')
            && trimmed.LastIndexOf(RunnerVersionMarker, StringComparison.Ordinal) > 0;
    }

    /// <summary>
    /// Returns true when a stored execution location matches the requested location.
    /// A requested location with a runner version suffix matches only that exact version;
    /// a plain machine name also matches stored locations with a runner version suffix.
    /// </summary>
    public static bool MatchesExecutionLocation(string? executionLocation, string requestedLocation)
    {
        if (string.IsNullOrWhiteSpace(executionLocation) || string.IsNullOrWhiteSpace(requestedLocation))
            return false;

        var trimmed = executionLocation.Trim();
        var requestedTrimmed = requestedLocation.Trim();
        if (string.Equals(trimmed, requestedTrimmed, StringComparison.OrdinalIgnoreCase))
            return true;

        if (HasMachineExecutionLocationVersion(requestedTrimmed))
            return false;

        return string.Equals(
            GetMachineNameFromExecutionLocation(trimmed),
            requestedTrimmed,
            StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>
    /// Builds the "flow_{name}_v{version}" attribution for a job created by another flow.
    /// Returns "flow_Unknown" when the parent job or its agent cannot be resolved.
    /// </summary>
    public static async Task<string> ResolveFlowParentExecutedByAsync(IUnitOfWork unitOfWork, Guid? parentJobId, Guid tenantId)
    {
        var parentJob = parentJobId.HasValue
            ? await unitOfWork.JobRepo
                .GetByConditionAsync(w => w.Id == parentJobId.Value && w.TenantId == tenantId)
                .IgnoreQueryFilters()
                .AsNoTracking()
                .FirstOrDefaultAsync()
            : null;

        var parentAgent = parentJob == null
            ? null
            : await unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w => w.Id == parentJob.FlowVersionId)
                .IgnoreQueryFilters()
                .Include(s => s.Flow)
                .AsNoTracking()
                .FirstOrDefaultAsync();

        return parentAgent?.Flow != null
            ? $"flow_{parentAgent.Flow.Name}_v{parentAgent.VersionNumber}"
            : "flow_Unknown";
    }
}
