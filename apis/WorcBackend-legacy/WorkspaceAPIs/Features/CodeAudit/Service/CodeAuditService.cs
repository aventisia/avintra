namespace WorkspaceAPIs.Services;

public class CodeAuditService : ICodeAuditService
{
    private const int MaxPageSize = 100;
    private const int DefaultPageSize = 25;
    private const int MaxExportRows = 10_000;
    private const int MaxConversationOptions = 50;

    private readonly ILogger<CodeAuditService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IHttpContextAccessor _httpContextAccessor;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly CodeAuditIngestConfig _ingestConfig;
    private readonly Guid _userId;
    private readonly Guid _tenantId;

    public CodeAuditService(
        ILogger<CodeAuditService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService,
        EnvironmentConfig environmentConfig,
        CodeAuditIngestConfig ingestConfig)
    {
        _logger = logger;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _httpContextAccessor = httpContextAccessor;
        _environmentConfig = environmentConfig;
        _ingestConfig = ingestConfig;

        _userId = Guid.TryParse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid"), out var userId)
            ? userId
            : Guid.Empty;
        _tenantId = Guid.TryParse(httpContextAccessor.HttpContext?.User?.FindFirstValue("tntid"), out var tenantId)
            ? tenantId
            : _currentTenantService.CurrentTenantId;
    }

    /// <summary>
    /// Stores one code sandbox run under the caller's workspace and user when the LLM Pipeline signed the request.
    /// </summary>
    public async Task<ServiceResponse<CodeAuditEntryCreatedDto>> InsertCodeAuditEntryAsync(InsertCodeAuditEntryDto insertCodeAuditEntryDto)
    {
        var serviceResponse = ServiceResponse<CodeAuditEntryCreatedDto>.Create("Failed to store code audit entry", 500);

        try
        {
            if (_userId == Guid.Empty || _tenantId == Guid.Empty)
                return serviceResponse.Update("Unauthorized", 401);

            if (!await CodeAuditIngestTokenHelper.IsValidAsync(_httpContextAccessor.HttpContext, _environmentConfig, _userId, _tenantId))
                return serviceResponse.Update("Only the LLM Pipeline may store code audit entries", 403);

            if (insertCodeAuditEntryDto is null)
                return serviceResponse.Update("The audit entry is required", 400);

            var outcome = CodeAuditHelpers.NormalizeOutcome(insertCodeAuditEntryDto.Outcome);
            if (!CodeAuditHelpers.IsAllowedOutcome(outcome))
                return serviceResponse.Update("Invalid outcome", 400);

            var duplicate = await FindStoredEntryAsync(insertCodeAuditEntryDto.EntryId);
            if (duplicate is not null)
                return serviceResponse.Update("Code audit entry already stored", 200, duplicate);

            var refusal = await FindIngestRefusalAsync();
            if (refusal is not null)
            {
                _logger.LogWarning("Refused a code audit entry for tenant {TenantId} user {UserId}: {Reason}.", _tenantId, _userId, refusal.Value.Reason);
                if (refusal.Value.RetryAfterSeconds is { } retryAfterSeconds)
                    _httpContextAccessor.HttpContext!.Response.Headers["Retry-After"] = retryAfterSeconds.ToString(System.Globalization.CultureInfo.InvariantCulture);
                return serviceResponse.Update(refusal.Value.Reason, 429);
            }

            var codeTruncated = insertCodeAuditEntryDto.CodeTruncated;
            var code = CodeAuditHelpers.Truncate(insertCodeAuditEntryDto.Code ?? string.Empty, CodeAuditHelpers.MaxCodeChars, ref codeTruncated);

            var entry = new CodeAuditEntry
            {
                Id = Guid.NewGuid(),
                TenantId = _tenantId,
                ClientEntryId = insertCodeAuditEntryDto.EntryId,
                UserId = _userId,
                ConversationId = await ResolveOwnedConversationIdAsync(insertCodeAuditEntryDto.ConversationId),
                SandboxId = CodeAuditHelpers.NormalizeText(insertCodeAuditEntryDto.SandboxId, CodeAuditHelpers.MaxSandboxIdChars),
                Timestamp = DateTimeOffset.UtcNow,
                CodeSha256 = CodeAuditHelpers.ResolveCodeSha256(code),
                Code = code,
                CodeTruncated = codeTruncated,
                Outcome = outcome,
                ExitCode = insertCodeAuditEntryDto.ExitCode,
                TimedOut = insertCodeAuditEntryDto.TimedOut,
                OomKilled = insertCodeAuditEntryDto.OomKilled,
                OutputLimitHit = insertCodeAuditEntryDto.OutputLimitHit,
                DurationMs = insertCodeAuditEntryDto.DurationMs is >= 0 ? insertCodeAuditEntryDto.DurationMs : null,
                WorkspaceReset = insertCodeAuditEntryDto.WorkspaceReset,
                Error = CodeAuditHelpers.NormalizeText(insertCodeAuditEntryDto.Error, CodeAuditHelpers.MaxErrorChars),
                Files = CodeAuditHelpers.NormalizeFiles(insertCodeAuditEntryDto.Files),
            };

            await _unitOfWork.CodeAuditEntryRepo.InsertAsync(entry);
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to store code audit entry for tenant {TenantId}.", _tenantId);
                return serviceResponse;
            }

            return serviceResponse.Update("Code audit entry stored", 201, new CodeAuditEntryCreatedDto
            {
                Id = entry.Id,
                Timestamp = entry.Timestamp,
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while storing a code audit entry for tenant {TenantId}.", _tenantId);
            return serviceResponse;
        }
    }

    private async Task<CodeAuditEntryCreatedDto?> FindStoredEntryAsync(Guid? clientEntryId)
    {
        if (clientEntryId is null)
            return null;

        return await _unitOfWork.CodeAuditEntryRepo
            .GetByConditionAsync(e => e.TenantId == _tenantId && e.ClientEntryId == clientEntryId)
            .Select(e => new CodeAuditEntryCreatedDto { Id = e.Id, Timestamp = e.Timestamp })
            .FirstOrDefaultAsync();
    }

    private async Task<(string Reason, int? RetryAfterSeconds)?> FindIngestRefusalAsync()
    {
        var since = DateTimeOffset.UtcNow.AddMinutes(-1);
        var recent = _unitOfWork.CodeAuditEntryRepo.GetByConditionAsync(e => e.TenantId == _tenantId && e.Timestamp >= since);

        if (_ingestConfig.MaxEntriesPerUserPerMinute > 0 && await recent.CountAsync(e => e.UserId == _userId) >= _ingestConfig.MaxEntriesPerUserPerMinute)
            return ("Too many code audit entries from this user; retry in a minute", 60);

        if (_ingestConfig.MaxEntriesPerWorkspacePerMinute > 0 && await recent.CountAsync() >= _ingestConfig.MaxEntriesPerWorkspacePerMinute)
            return ("Too many code audit entries for this workspace; retry in a minute", 60);

        if (_ingestConfig.MaxEntriesPerWorkspace > 0
            && await _unitOfWork.CodeAuditEntryRepo.GetByConditionAsync(e => e.TenantId == _tenantId).CountAsync() >= _ingestConfig.MaxEntriesPerWorkspace)
            return ("The workspace's code audit storage is full", null);

        return null;
    }

    /// <summary>
    /// Retrieves a filtered page of the workspace's code audit entries, newest first.
    /// </summary>
    public async Task<ServiceResponse<CodeAuditEntryPageDto>> GetCodeAuditEntriesAsync(CodeAuditFilterDto codeAuditFilterDto)
    {
        var serviceResponse = ServiceResponse<CodeAuditEntryPageDto>.Create("Failed to fetch code audit entries", 500);

        try
        {
            if (_tenantId == Guid.Empty)
                return serviceResponse.Update("Unauthorized", 401);

            codeAuditFilterDto ??= new CodeAuditFilterDto();
            var filterError = ValidateFilter(codeAuditFilterDto);
            if (filterError is not null)
                return serviceResponse.Update(filterError, 400);

            var page = Math.Max(1, codeAuditFilterDto.Page);
            var pageSize = codeAuditFilterDto.PageSize <= 0
                ? DefaultPageSize
                : Math.Min(codeAuditFilterDto.PageSize, MaxPageSize);

            var skip = ((long)page - 1) * pageSize;
            if (skip > int.MaxValue)
                return serviceResponse.Update("Page is out of range", 400);

            var query = BuildFilteredQuery(codeAuditFilterDto);
            var totalCount = await query.CountAsync();
            var rows = await query
                .OrderByDescending(e => e.Timestamp)
                .ThenByDescending(e => e.Id)
                .Skip((int)skip)
                .Take(pageSize)
                .Select(e => new
                {
                    e.Id,
                    e.Timestamp,
                    e.UserId,
                    e.ConversationId,
                    e.Outcome,
                    e.ExitCode,
                    e.TimedOut,
                    e.OomKilled,
                    e.OutputLimitHit,
                    e.DurationMs,
                    e.Files,
                    e.CodeTruncated,
                    e.Error,
                })
                .ToListAsync();

            var users = await LoadUsersAsync(rows.Select(row => row.UserId));
            var conversations = await LoadConversationsAsync(rows.Where(row => row.ConversationId.HasValue).Select(row => row.ConversationId!.Value));

            var items = rows.Select(row =>
            {
                users.TryGetValue(row.UserId, out var user);
                string? title = null;
                if (row.ConversationId.HasValue)
                    conversations.TryGetValue(row.ConversationId.Value, out title);

                return new CodeAuditEntryRowDto
                {
                    Id = row.Id,
                    Timestamp = row.Timestamp,
                    UserId = row.UserId,
                    UserName = user?.UserName,
                    FirstName = user?.FirstName,
                    LastName = user?.LastName,
                    ConversationId = row.ConversationId,
                    ConversationTitle = title,
                    Outcome = row.Outcome,
                    ExitCode = row.ExitCode,
                    TimedOut = row.TimedOut,
                    OomKilled = row.OomKilled,
                    OutputLimitHit = row.OutputLimitHit,
                    DurationMs = row.DurationMs,
                    FilesCount = row.Files.Count,
                    CodeTruncated = row.CodeTruncated,
                    Error = row.Error,
                };
            }).ToList();

            return serviceResponse.Update(null, 200, new CodeAuditEntryPageDto
            {
                Items = items,
                TotalCount = totalCount,
                Page = page,
                PageSize = pageSize,
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while fetching code audit entries for tenant {TenantId}.", _tenantId);
            return serviceResponse;
        }
    }

    /// <summary>
    /// Retrieves one code audit entry with its redacted code.
    /// </summary>
    public async Task<ServiceResponse<CodeAuditEntryDetailDto>> GetCodeAuditEntryAsync(Guid entryId)
    {
        var serviceResponse = ServiceResponse<CodeAuditEntryDetailDto>.Create("Failed to fetch code audit entry", 500);

        try
        {
            if (_tenantId == Guid.Empty)
                return serviceResponse.Update("Unauthorized", 401);

            var entry = await _unitOfWork.CodeAuditEntryRepo
                .GetByConditionAsync(e => e.TenantId == _tenantId && e.Id == entryId)
                .FirstOrDefaultAsync();

            if (entry is null)
                return serviceResponse.Update("Code audit entry not found", 404);

            var detail = entry.Adapt<CodeAuditEntryDetailDto>();
            var users = await LoadUsersAsync(new[] { entry.UserId });
            if (users.TryGetValue(entry.UserId, out var user))
            {
                detail.UserName = user.UserName;
                detail.FirstName = user.FirstName;
                detail.LastName = user.LastName;
            }

            if (entry.ConversationId.HasValue)
            {
                var conversations = await LoadConversationsAsync(new[] { entry.ConversationId.Value });
                if (conversations.TryGetValue(entry.ConversationId.Value, out var title))
                    detail.ConversationTitle = title;
            }

            return serviceResponse.Update(null, 200, detail);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while fetching code audit entry {EntryId} for tenant {TenantId}.", entryId, _tenantId);
            return serviceResponse;
        }
    }

    /// <summary>
    /// Retrieves conversations that have code audit entries, for the conversation filter.
    /// </summary>
    public async Task<ServiceResponse<IEnumerable<CodeAuditConversationOptionDto>>> GetCodeAuditConversationsAsync(string? query)
    {
        var serviceResponse = ServiceResponse<IEnumerable<CodeAuditConversationOptionDto>>.Create("Failed to fetch conversations", 500);

        try
        {
            if (_tenantId == Guid.Empty)
                return serviceResponse.Update("Unauthorized", 401);

            var entries = _unitOfWork.CodeAuditEntryRepo.GetAllAsync().Where(e => e.TenantId == _tenantId);
            var conversations = _unitOfWork.ConversationRepo.GetByConditionAsync(c =>
                c.TenantId == _tenantId &&
                entries.Any(e => e.ConversationId == c.Id));

            var trimmedQuery = query?.Trim();
            if (!string.IsNullOrEmpty(trimmedQuery))
            {
                var pattern = $"%{EscapeLikePattern(trimmedQuery)}%";
                if (Guid.TryParse(trimmedQuery, out var queryId))
                {
                    conversations = conversations.Where(c =>
                        c.Id == queryId ||
                        (c.Title != null && EF.Functions.ILike(c.Title, pattern, "\\")));
                }
                else
                {
                    conversations = conversations.Where(c => c.Title != null && EF.Functions.ILike(c.Title, pattern, "\\"));
                }
            }

            var options = await conversations
                .OrderBy(c => c.Title)
                .Take(MaxConversationOptions)
                .Select(c => new CodeAuditConversationOptionDto
                {
                    ConversationId = c.Id,
                    Title = c.Title,
                })
                .ToListAsync();

            return serviceResponse.Update(null, 200, options);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while fetching code audit conversations for tenant {TenantId}.", _tenantId);
            return serviceResponse;
        }
    }

    /// <summary>
    /// Retrieves the workspace's code audit retention period.
    /// </summary>
    public async Task<ServiceResponse<CodeAuditRetentionDto>> GetCodeAuditRetentionAsync()
    {
        var serviceResponse = ServiceResponse<CodeAuditRetentionDto>.Create("Failed to fetch code audit retention", 500);

        try
        {
            if (_tenantId == Guid.Empty)
                return serviceResponse.Update("Unauthorized", 401);

            var settings = await _unitOfWork.CodeAuditSettingsRepo
                .GetByConditionAsync(s => s.TenantId == _tenantId)
                .FirstOrDefaultAsync();

            return serviceResponse.Update(null, 200, new CodeAuditRetentionDto
            {
                RetentionDays = settings?.RetentionDays ?? CodeAuditHelpers.DefaultRetentionDays,
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while fetching code audit retention for tenant {TenantId}.", _tenantId);
            return serviceResponse;
        }
    }

    /// <summary>
    /// Validates and saves the workspace's code audit retention period.
    /// </summary>
    public async Task<ServiceResponse<CodeAuditRetentionDto>> UpdateCodeAuditRetentionAsync(CodeAuditRetentionUpdateDto codeAuditRetentionUpdateDto)
    {
        var serviceResponse = ServiceResponse<CodeAuditRetentionDto>.Create("Failed to save code audit retention", 500);

        try
        {
            if (_userId == Guid.Empty || _tenantId == Guid.Empty)
                return serviceResponse.Update("Unauthorized", 401);

            if (codeAuditRetentionUpdateDto is null
                || codeAuditRetentionUpdateDto.RetentionDays < CodeAuditHelpers.MinRetentionDays
                || codeAuditRetentionUpdateDto.RetentionDays > CodeAuditHelpers.MaxRetentionDays)
            {
                return serviceResponse.Update(
                    $"Retention days must be between {CodeAuditHelpers.MinRetentionDays} and {CodeAuditHelpers.MaxRetentionDays}",
                    400);
            }

            var retentionDays = codeAuditRetentionUpdateDto.RetentionDays;
            CodeAuditSettings? settings = null;
            var saved = false;

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                // IMPORTANT NOTE: serialize first saves for the same tenant; the loser must re-read the
                // winner's committed row after the transaction-scoped advisory lock is released, or the
                // unique TenantId index would reject the insert.
                await _unitOfWork.AcquireAdvisoryLockAsync($"code-audit-settings:{_tenantId}");

                var existing = await _unitOfWork.CodeAuditSettingsRepo
                    .GetByConditionAsync(s => s.TenantId == _tenantId)
                    .FirstOrDefaultAsync();
                settings = existing ?? new CodeAuditSettings();
                if (existing is null)
                {
                    settings.TenantId = _tenantId;
                    settings.CreatedByUserId = _userId;
                    settings.LastModifiedByUserId = _userId;
                    settings.RetentionDays = retentionDays;
                    await _unitOfWork.CodeAuditSettingsRepo.InsertAsync(settings);
                }
                else
                {
                    settings.LastModifiedByUserId = _userId;
                    settings.LastModifiedOn = DateTimeOffset.UtcNow;
                    settings.RetentionDays = retentionDays;
                    _unitOfWork.CodeAuditSettingsRepo.Update(settings);
                }

                saved = await _unitOfWork.SaveAsync();
            });

            if (!saved || settings is null)
            {
                _logger.LogError("Failed to save code audit retention for tenant {TenantId}.", _tenantId);
                return serviceResponse;
            }

            return serviceResponse.Update("Code audit retention saved", 200, new CodeAuditRetentionDto
            {
                RetentionDays = settings.RetentionDays,
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while saving code audit retention for tenant {TenantId}.", _tenantId);
            return serviceResponse;
        }
    }

    /// <summary>
    /// Exports the filtered code audit entries as a CSV file.
    /// </summary>
    public async Task<ServiceResponse<FileStreamResult>> ExportCodeAuditEntriesAsync(CodeAuditFilterDto codeAuditFilterDto)
    {
        var serviceResponse = ServiceResponse<FileStreamResult>.Create("Failed to export code audit entries", 500);
        FileStream? exportStream = null;

        try
        {
            if (_tenantId == Guid.Empty)
                return serviceResponse.Update("Unauthorized", 401);

            codeAuditFilterDto ??= new CodeAuditFilterDto();
            var filterError = ValidateFilter(codeAuditFilterDto);
            if (filterError is not null)
                return serviceResponse.Update(filterError, 400);

            var query = BuildFilteredQuery(codeAuditFilterDto)
                .OrderByDescending(e => e.Timestamp)
                .ThenByDescending(e => e.Id)
                .Take(MaxExportRows);

            var path = Path.Combine(Path.GetTempPath(), $"code-audit-{Guid.NewGuid():N}.csv");
            exportStream = new FileStream(
                path,
                FileMode.CreateNew,
                FileAccess.ReadWrite,
                FileShare.None,
                64 * 1024,
                FileOptions.Asynchronous | FileOptions.DeleteOnClose);

            await CsvDataExporterUtil.WriteCsvAsync(exportStream, StreamCodeAuditExportRowsAsync(query));
            await exportStream.FlushAsync();
            exportStream.Position = 0;

            var file = new FileStreamResult(exportStream, "text/csv")
            {
                FileDownloadName = $"code-audit-{DateTime.UtcNow:yyyy-MM-dd}.csv",
            };
            exportStream = null;

            return serviceResponse.Update("Code audit entries exported", 200, file);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while exporting code audit entries for tenant {TenantId}.", _tenantId);
            return serviceResponse;
        }
        finally
        {
            if (exportStream != null)
                await exportStream.DisposeAsync();
        }
    }

    private async IAsyncEnumerable<CodeAuditEntryExportDto> StreamCodeAuditExportRowsAsync(IQueryable<CodeAuditEntry> query)
    {
        var users = _unitOfWork.WorkspaceUserRepo.GetByConditionAsync(u => u.TenantId == _tenantId);
        var conversations = _unitOfWork.ConversationRepo.GetByConditionAsync(c => c.TenantId == _tenantId);
        var rows = from entry in query
                   join user in users on entry.UserId equals user.Id into userGroup
                   from user in userGroup.DefaultIfEmpty()
                   join conversation in conversations on entry.ConversationId equals (Guid?)conversation.Id into conversationGroup
                   from conversation in conversationGroup.DefaultIfEmpty()
                   select new
                   {
                       entry.Timestamp,
                       entry.UserId,
                       FirstName = user == null ? null : user.FirstName,
                       LastName = user == null ? null : user.LastName,
                       UserName = user == null ? null : user.UserName,
                       entry.ConversationId,
                       ConversationTitle = conversation == null ? null : conversation.Title,
                       entry.Outcome,
                       entry.ExitCode,
                       entry.TimedOut,
                       entry.OomKilled,
                       entry.OutputLimitHit,
                       entry.DurationMs,
                       entry.SandboxId,
                       entry.CodeSha256,
                       entry.CodeTruncated,
                       entry.WorkspaceReset,
                       entry.Files,
                       entry.Code,
                       entry.Error,
                   };

        await foreach (var row in rows.AsAsyncEnumerable())
        {
            yield return new CodeAuditEntryExportDto
            {
                Timestamp = row.Timestamp.UtcDateTime.ToString("yyyy-MM-dd HH:mm:ss"),
                Person = FormatPerson(row.FirstName, row.LastName, row.UserName, row.UserId),
                UserName = row.UserName,
                ConversationId = row.ConversationId,
                ConversationTitle = row.ConversationTitle,
                Outcome = row.Outcome,
                ExitCode = row.ExitCode,
                TimedOut = row.TimedOut,
                OomKilled = row.OomKilled,
                OutputLimitHit = row.OutputLimitHit,
                DurationMs = row.DurationMs,
                SandboxId = row.SandboxId,
                CodeSha256 = row.CodeSha256,
                CodeTruncated = row.CodeTruncated,
                WorkspaceReset = row.WorkspaceReset,
                Files = string.Join("\n", row.Files),
                Code = row.Code,
                Error = row.Error,
            };
        }
    }

    private IQueryable<CodeAuditEntry> BuildFilteredQuery(CodeAuditFilterDto filter)
    {
        var query = _unitOfWork.CodeAuditEntryRepo.GetByConditionAsync(e => e.TenantId == _tenantId);

        if (filter.UserId.HasValue)
        {
            var userId = filter.UserId.Value;
            query = query.Where(e => e.UserId == userId);
        }

        if (filter.ConversationId.HasValue)
        {
            var conversationId = filter.ConversationId.Value;
            query = query.Where(e => e.ConversationId == conversationId);
        }

        if (filter.From.HasValue)
        {
            var from = filter.From.Value.ToUniversalTime();
            query = query.Where(e => e.Timestamp >= from);
        }

        if (filter.To.HasValue)
        {
            var to = filter.To.Value.ToUniversalTime();
            query = query.Where(e => e.Timestamp <= to);
        }

        if (!string.IsNullOrWhiteSpace(filter.Outcome))
        {
            var outcome = filter.Outcome.Trim().ToLowerInvariant();
            query = query.Where(e => e.Outcome == outcome);
        }

        return query;
    }

    private static string? ValidateFilter(CodeAuditFilterDto filter)
    {
        if (filter.From.HasValue && filter.To.HasValue && filter.From.Value > filter.To.Value)
            return "Start date cannot be greater than end date";

        if (!string.IsNullOrWhiteSpace(filter.Outcome) && !CodeAuditHelpers.IsAllowedOutcome(filter.Outcome))
            return "Invalid outcome";

        return null;
    }

    private async Task<Guid?> ResolveOwnedConversationIdAsync(Guid? conversationId)
    {
        if (!conversationId.HasValue || conversationId.Value == Guid.Empty)
            return null;

        var owned = await _unitOfWork.ConversationRepo
            .GetByConditionAsync(c =>
                c.TenantId == _tenantId &&
                c.UserId == _userId &&
                c.Id == conversationId.Value)
            .AnyAsync();

        return owned ? conversationId : null;
    }

    private async Task<Dictionary<Guid, WorkspaceUser>> LoadUsersAsync(IEnumerable<Guid> userIds)
    {
        var ids = userIds.Distinct().ToList();
        if (ids.Count == 0)
            return new Dictionary<Guid, WorkspaceUser>();

        var users = await _unitOfWork.WorkspaceUserRepo
            .GetByConditionAsync(u => u.TenantId == _tenantId && ids.Contains(u.Id))
            .ToListAsync();

        return users.ToDictionary(u => u.Id);
    }

    private async Task<Dictionary<Guid, string?>> LoadConversationsAsync(IEnumerable<Guid> conversationIds)
    {
        var ids = conversationIds.Distinct().ToList();
        if (ids.Count == 0)
            return new Dictionary<Guid, string?>();

        var conversations = await _unitOfWork.ConversationRepo
            .GetByConditionAsync(c => c.TenantId == _tenantId && ids.Contains(c.Id))
            .Select(c => new { c.Id, c.Title })
            .ToListAsync();

        return conversations.ToDictionary(c => c.Id, c => c.Title);
    }

    private static string FormatPerson(WorkspaceUser? user, Guid userId) =>
        user is null
            ? userId.ToString()
            : FormatPerson(user.FirstName, user.LastName, user.UserName, userId);

    private static string FormatPerson(string? firstName, string? lastName, string? userName, Guid userId)
    {
        var name = string.Join(" ", new[] { firstName, lastName }.Where(part => !string.IsNullOrWhiteSpace(part)));
        if (!string.IsNullOrWhiteSpace(name))
            return name;

        return string.IsNullOrWhiteSpace(userName) ? userId.ToString() : userName;
    }

    private static string EscapeLikePattern(string value) =>
        value.Replace("\\", "\\\\").Replace("%", "\\%").Replace("_", "\\_");
}
