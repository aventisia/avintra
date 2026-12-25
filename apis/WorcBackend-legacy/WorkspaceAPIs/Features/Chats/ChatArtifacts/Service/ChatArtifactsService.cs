using Microsoft.Extensions.Caching.Memory;

namespace WorkspaceAPIs.Services;

public partial class ChatArtifactsService : IChatArtifactsService
{
    private readonly ILogger<ChatArtifactsService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IServiceProvider _serviceProvider;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly IMemoryCache _memoryCache;
    private readonly Guid _userId;

    public ChatArtifactsService(
        ILogger<ChatArtifactsService> logger,
        IUnitOfWork unitOfWork,
        EnvironmentConfig environmentConfig,
        ICurrentTenantService currentTenantService,
        IServiceProvider serviceProvider,
        IHttpClientFactory httpClientFactory,
        IMemoryCache memoryCache,
        IHttpContextAccessor httpContextAccessor)
    {
        _logger = logger;
        _unitOfWork = unitOfWork;
        _environmentConfig = environmentConfig;
        _currentTenantService = currentTenantService;
        _serviceProvider = serviceProvider;
        _httpClientFactory = httpClientFactory;
        _memoryCache = memoryCache;
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
    }

    private IChatAutomationsService Automations => _serviceProvider.GetRequiredService<IChatAutomationsService>();

    public async Task<ServiceResponse<IEnumerable<ChatArtifactDto>>> GetChatArtifactsAsync(Guid conversationId, bool withContent = true)
    {
        var serviceResponse = ServiceResponse<IEnumerable<ChatArtifactDto>>.Create("Failed to fetch chat artifacts", 500);

        try
        {
            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .SingleOrDefaultAsync();

            if (conversation == null)
                return serviceResponse.Update("Conversation not found", 404);

            var query = _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.ConversationId == conversationId)
                .OrderByDescending(o => o.CreatedOn)
                .AsNoTracking();

            // IMPORTANT NOTE: without storage the content is the row's data URL, so leaving it out keeps the list light.
            var artifacts = withContent
                ? await query.ProjectToType<ChatArtifactDto>().ToListAsync()
                : await query
                    .Select(w => new ChatArtifactDto
                    {
                        Id = w.Id,
                        ConversationId = w.ConversationId,
                        Name = w.Name,
                        ContentType = w.ContentType,
                        SizeBytes = w.SizeBytes,
                        BlobPath = string.Empty,
                        Origin = w.Origin,
                        VersionNumber = w.VersionNumber,
                        PreviousVersionId = w.PreviousVersionId,
                        CreatedOn = w.CreatedOn,
                    })
                    .ToListAsync();

            return serviceResponse.Update(null, 200, artifacts);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving chat artifacts for Conversation ID {conversationId}.", conversationId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<IEnumerable<ChatArtifactDto>>> GetAllChatArtifactsAsync()
    {
        var serviceResponse = ServiceResponse<IEnumerable<ChatArtifactDto>>.Create("Failed to fetch chat artifacts", 500);

        try
        {
            var artifacts = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.Conversation.UserId == _userId)
                .OrderByDescending(o => o.CreatedOn)
                .AsNoTracking()
                .ProjectToType<ChatArtifactDto>()
                .ToListAsync();

            return serviceResponse.Update(null, 200, artifacts);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving all chat artifacts.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ChatArtifactDto>> GetChatArtifactAsync(Guid chatArtifactId)
    {
        var serviceResponse = ServiceResponse<ChatArtifactDto>.Create("Failed to fetch chat artifact", 500);

        try
        {
            var artifact = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.Id == chatArtifactId)
                .AsNoTracking()
                .ProjectToType<ChatArtifactDto>()
                .SingleOrDefaultAsync();

            if (artifact == null)
                return serviceResponse.Update("Chat artifact not found", 404);

            var ownsConversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == artifact.ConversationId && w.UserId == _userId)
                .AnyAsync();

            if (!ownsConversation)
                return serviceResponse.Update("Chat artifact not found", 404);

            if (artifact.BlobPath.StartsWith(ChatArtifactsHelpers.BlobPrefix, StringComparison.Ordinal))
                artifact.BlobPath = await ReadBlobAsDataUrlAsync(artifact.BlobPath, artifact.ContentType);

            return serviceResponse.Update(null, 200, artifact);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving chat artifact {chatArtifactId}.", chatArtifactId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ChatArtifactDto>> InsertChatArtifactAsync(InsertChatArtifactDto insertChatArtifactDto)
    {
        var serviceResponse = ServiceResponse<ChatArtifactDto>.Create("Failed to insert chat artifact", 500);

        try
        {
            insertChatArtifactDto = TrimDtoStringPropsUtil.TrimDtoStringProps(insertChatArtifactDto);

            if (insertChatArtifactDto.SizeBytes <= 0 || insertChatArtifactDto.SizeBytes > ChatArtifactsHelpers.MaxFileBytes)
                return serviceResponse.Update("Each file must be larger than 0 bytes and 10 MB or smaller.", 400);

            if (string.IsNullOrWhiteSpace(insertChatArtifactDto.BlobPath))
                return serviceResponse.Update("Blob path is required.", 400);

            if (insertChatArtifactDto.BlobPath.StartsWith("data:", StringComparison.OrdinalIgnoreCase) &&
                ChatArtifactsHelpers.TryGetDataUrlSizeBytes(insertChatArtifactDto.BlobPath, out var blobBytes) &&
                blobBytes > ChatArtifactsHelpers.MaxFileBytes)
                return serviceResponse.Update("Each file must be 10 MB or smaller.", 400);

            var isGeneratedArtifact = string.Equals(insertChatArtifactDto.Origin, "Generated", StringComparison.Ordinal);
            var extensionAllowed = isGeneratedArtifact
                ? ChatArtifactsHelpers.IsAllowedGeneratedExtension(Path.GetExtension(insertChatArtifactDto.Name))
                : ChatArtifactsHelpers.IsAllowedExtension(Path.GetExtension(insertChatArtifactDto.Name));
            var mimeAllowed = isGeneratedArtifact
                ? ChatArtifactsHelpers.IsAllowedGeneratedMimeType(insertChatArtifactDto.ContentType)
                : ChatArtifactsHelpers.IsAllowedMimeType(insertChatArtifactDto.ContentType);

            if (!extensionAllowed || !mimeAllowed)
                return serviceResponse.Update($"File type '{insertChatArtifactDto.ContentType}' is not supported.", 400);

            if (!string.Equals(insertChatArtifactDto.Origin, "Generated", StringComparison.Ordinal) &&
                !string.Equals(insertChatArtifactDto.Origin, "Uploaded", StringComparison.Ordinal))
                return serviceResponse.Update("Origin must be Generated or Uploaded.", 400);

            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == insertChatArtifactDto.ConversationId && w.UserId == _userId)
                .SingleOrDefaultAsync();

            if (conversation == null)
                return serviceResponse.Update("Conversation not found", 404);

            var artifact = insertChatArtifactDto.Adapt<ChatArtifact>();
            artifact.CreatedByUserId = _userId;
            artifact.LastModifiedByUserId = _userId;

            if (!artifact.BlobPath.StartsWith("data:", StringComparison.OrdinalIgnoreCase))
                return serviceResponse.Update("File content must be sent as a data URL.", 400);

            byte[]? uploadedBytes = null;
            if (string.Equals(artifact.Origin, "Uploaded", StringComparison.Ordinal))
            {
                uploadedBytes = ChatArtifactsHelpers.TryDecodeBase64DataUrl(artifact.BlobPath);
                if (uploadedBytes is null || uploadedBytes.Length == 0 || uploadedBytes.Length > ChatArtifactsHelpers.MaxFileBytes)
                    return serviceResponse.Update("Each uploaded file must be sent as a base64 data URL, larger than 0 bytes and 10 MB or smaller.", 400);

                artifact.SizeBytes = uploadedBytes.Length;
            }

            var latest = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.ConversationId == artifact.ConversationId && w.Origin == artifact.Origin && w.Name.ToLower() == artifact.Name.ToLower())
                .OrderByDescending(o => o.VersionNumber)
                .AsNoTracking()
                .FirstOrDefaultAsync();

            if (uploadedBytes is not null)
            {
                if (latest is not null && await IsSameContentAsync(latest, artifact.ContentType, uploadedBytes))
                    return serviceResponse.Update(null, 200, latest.Adapt<ChatArtifactDto>());

                artifact.BlobPath = await StoreFileBytesAsync(artifact.ConversationId, artifact.Name, artifact.ContentType, uploadedBytes);
            }

            artifact.VersionNumber = (latest?.VersionNumber ?? 0) + 1;
            artifact.PreviousVersionId = latest?.Id;

            await _unitOfWork.ChatArtifactRepo.InsertAsync(artifact);

            if (!await _unitOfWork.SaveAsync())
            {
                if (uploadedBytes is not null)
                    await DeleteBlobsAsync([artifact]);

                return serviceResponse.Update("An error occurred while saving changes.", 500);
            }

            return serviceResponse.Update("Chat artifact added", 201, artifact.Adapt<ChatArtifactDto>());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while inserting chat artifact for Conversation ID {conversationId}", insertChatArtifactDto?.ConversationId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ChatArtifactDto>> GenerateFromSpecAsync(GenerateFromSpecDto generateFromSpecDto)
    {
        var serviceResponse = ServiceResponse<ChatArtifactDto>.Create("Failed to generate file from spec", 500);

        try
        {
            generateFromSpecDto = TrimDtoStringPropsUtil.TrimDtoStringProps(generateFromSpecDto);

            var synthesized = ChatArtifactsHelpers.TrySynthesizeSpecFile(generateFromSpecDto.Spec);
            if (synthesized is null)
                return serviceResponse.Update("Spec is not a valid doc-spec, sheet-spec or slide-spec block.", 400);

            var ownsConversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == generateFromSpecDto.ConversationId && w.UserId == _userId)
                .AnyAsync();
            if (!ownsConversation)
                return serviceResponse.Update("Conversation not found", 404);

            var artifact = await StoreSynthesizedFileAsync(generateFromSpecDto.ConversationId, synthesized);
            if (artifact is null)
                return serviceResponse.Update("An error occurred while saving changes.", 500);

            return serviceResponse.Update("File generated", 201, artifact.Adapt<ChatArtifactDto>());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while generating file from spec for Conversation ID {conversationId}", generateFromSpecDto?.ConversationId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ChatArtifactDto>> UpdateChatArtifactAsync(UpdateChatArtifactDto updateChatArtifactDto)
    {
        var serviceResponse = ServiceResponse<ChatArtifactDto>.Create("Failed to rename chat artifact", 500);

        try
        {
            var newName = updateChatArtifactDto.Name.Trim();
            if (!IsValidFileName(newName))
                return serviceResponse.Update("Enter a file name without \\ / : * ? \" < > | or #.", 400);

            var artifact = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.Id == updateChatArtifactDto.Id)
                .SingleOrDefaultAsync();

            if (artifact == null)
                return serviceResponse.Update("Chat artifact not found", 404);

            var ownsConversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == artifact.ConversationId && w.UserId == _userId)
                .AnyAsync();

            if (!ownsConversation)
                return serviceResponse.Update("Chat artifact not found", 404);

            if (!string.Equals(Path.GetExtension(newName), Path.GetExtension(artifact.Name), StringComparison.OrdinalIgnoreCase))
                return serviceResponse.Update($"Keep the {Path.GetExtension(artifact.Name)} extension.", 400);

            if (string.Equals(newName, artifact.Name, StringComparison.Ordinal))
                return serviceResponse.Update(null, 200, artifact.Adapt<ChatArtifactDto>());

            var currentName = artifact.Name.ToLower();
            var isNameTaken = !string.Equals(newName, artifact.Name, StringComparison.OrdinalIgnoreCase) &&
                await _unitOfWork.ChatArtifactRepo
                    .GetByConditionAsync(w => w.ConversationId == artifact.ConversationId && w.Name.ToLower() == newName.ToLower())
                    .AnyAsync();

            if (isNameTaken)
                return serviceResponse.Update("Another file in this chat already has that name.", 409);

            var versions = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.ConversationId == artifact.ConversationId && w.Origin == artifact.Origin && w.Name.ToLower() == currentName)
                .ToListAsync();

            var previousName = artifact.Name;
            foreach (var version in versions)
            {
                version.Name = newName;
                version.LastModifiedByUserId = _userId;
                _unitOfWork.ChatArtifactRepo.Update(version);
            }

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("An error occurred while saving changes.", 500);

            await Automations.RenameFileAsync(artifact.ConversationId, previousName, newName);
            return serviceResponse.Update("Chat artifact renamed", 200, artifact.Adapt<ChatArtifactDto>());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while renaming chat artifact {chatArtifactId}", CloudConnectorLogRedactor.SanitizeForLog(updateChatArtifactDto?.Id.ToString()));
            return serviceResponse;
        }
    }

    private static bool IsValidFileName(string name) =>
        Path.GetFileNameWithoutExtension(name).Trim().Length > 0 &&
        !ChatArtifactsHelpers.HasUnsafeNameCharacters(name) &&
        !name.Any(char.IsControl) &&
        name.IndexOfAny(Path.GetInvalidFileNameChars()) < 0;

    public async Task<ServiceResponse<bool>> DeleteChatArtifactAsync(Guid chatArtifactId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete chat artifact", 500);

        try
        {
            var artifact = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.Id == chatArtifactId)
                .SingleOrDefaultAsync();

            if (artifact == null)
                return serviceResponse.Update("Chat artifact not found", 404);

            var ownsConversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == artifact.ConversationId && w.UserId == _userId)
                .AnyAsync();

            if (!ownsConversation)
                return serviceResponse.Update("Chat artifact not found", 404);

            _unitOfWork.ChatArtifactRepo.Delete(artifact);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("An error occurred while saving changes.", 500);

            await DeleteBlobsAsync([artifact]);
            await Automations.PruneAsync([artifact.ConversationId]);
            return serviceResponse.Update("Chat artifact deleted", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while deleting chat artifact {chatArtifactId}", chatArtifactId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<string>> ShareChatArtifactAsync(Guid chatArtifactId)
    {
        var serviceResponse = ServiceResponse<string>.Create("Failed to share chat artifact", 500);

        try
        {
            var artifact = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.Id == chatArtifactId)
                .SingleOrDefaultAsync();

            if (artifact == null)
                return serviceResponse.Update("Chat artifact not found", 404);

            var ownsConversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == artifact.ConversationId && w.UserId == _userId)
                .AnyAsync();

            if (!ownsConversation)
                return serviceResponse.Update("Chat artifact not found", 404);

            if (!string.IsNullOrEmpty(artifact.ShareToken))
                return serviceResponse.Update("Chat artifact is already shared", 200, artifact.ShareToken);

            artifact.ShareToken = Guid.NewGuid().ToString("N");

            _unitOfWork.ChatArtifactRepo.Update(artifact);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("An error occurred while saving changes.", 500);

            return serviceResponse.Update("Chat artifact shared", 200, artifact.ShareToken);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while sharing chat artifact {chatArtifactId}", chatArtifactId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> UnshareChatArtifactAsync(Guid chatArtifactId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to stop sharing chat artifact", 500);

        try
        {
            var artifact = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.Id == chatArtifactId)
                .SingleOrDefaultAsync();

            if (artifact == null)
                return serviceResponse.Update("Chat artifact not found", 404);

            var ownsConversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == artifact.ConversationId && w.UserId == _userId)
                .AnyAsync();

            if (!ownsConversation)
                return serviceResponse.Update("Chat artifact not found", 404);

            artifact.ShareToken = null;

            _unitOfWork.ChatArtifactRepo.Update(artifact);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("An error occurred while saving changes.", 500);

            return serviceResponse.Update("Sharing stopped", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while unsharing chat artifact {chatArtifactId}", chatArtifactId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ChatArtifactDto>> GetSharedChatArtifactAsync(string shareToken)
    {
        var serviceResponse = ServiceResponse<ChatArtifactDto>.Create("Failed to fetch shared chat artifact", 500);

        try
        {
            if (string.IsNullOrWhiteSpace(shareToken))
                return serviceResponse.Update("Shared chat artifact not found", 404);

            var artifact = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.ShareToken == shareToken)
                .AsNoTracking()
                .ProjectToType<ChatArtifactDto>()
                .SingleOrDefaultAsync();

            if (artifact == null)
                return serviceResponse.Update("Shared chat artifact not found", 404);

            if (artifact.BlobPath.StartsWith(ChatArtifactsHelpers.BlobPrefix, StringComparison.Ordinal))
                artifact.BlobPath = await ReadBlobAsDataUrlAsync(artifact.BlobPath, artifact.ContentType);

            return serviceResponse.Update(null, 200, artifact);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving shared chat artifact.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<int>> DeleteMultipleChatArtifactsAsync(IEnumerable<Guid> chatArtifactIds)
    {
        var serviceResponse = ServiceResponse<int>.Create("Failed to delete chat artifacts", 500);

        try
        {
            if (chatArtifactIds == null || !chatArtifactIds.Any())
                return serviceResponse.Update("No chat artifact ids provided.", 400);

            var distinctIds = chatArtifactIds.Distinct().ToList();

            var artifacts = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => distinctIds.Contains(w.Id))
                .ToListAsync();

            if (artifacts.Count == 0)
                return serviceResponse.Update("Chat artifacts not found", 404);

            if (artifacts.Count != distinctIds.Count)
                return serviceResponse.Update("Some chat artifacts not found", 404);

            var conversationIds = artifacts.Select(a => a.ConversationId).Distinct().ToList();
            var ownedCount = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => conversationIds.Contains(w.Id) && w.UserId == _userId)
                .CountAsync();

            if (ownedCount != conversationIds.Count)
                return serviceResponse.Update("Chat artifacts not found", 404);

            _unitOfWork.ChatArtifactRepo.Delete(artifacts);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("An error occurred while saving changes.", 500);

            await DeleteBlobsAsync(artifacts);
            await Automations.PruneAsync(conversationIds);

            return serviceResponse.Update($"{artifacts.Count} chat artifacts deleted", 200, artifacts.Count);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while deleting chat artifacts with IDs {chatArtifactIds}", string.Join(", ", chatArtifactIds ?? Enumerable.Empty<Guid>()));
            return serviceResponse;
        }
    }

    public async Task SaveGeneratedFileAsync(Guid conversationId, string replyText, CancellationToken cancellationToken)
    {
        var synthesized = ChatArtifactsHelpers.TrySynthesizeSpecFile(replyText);
        if (synthesized is not null)
        {
            await StoreSynthesizedFileAsync(conversationId, synthesized, cancellationToken);
            return;
        }

        var file = ChatArtifactsHelpers.FindGeneratedFile(replyText);
        if (file is null)
            return;

        try
        {
            var bytes = Encoding.UTF8.GetBytes(file.Body);
            if (bytes.Length == 0 || bytes.Length > ChatArtifactsHelpers.MaxFileBytes)
            {
                _logger.LogWarning("Generated file {Name} in Conversation ID {conversationId} is empty or over the size limit; not stored.", file.Name, conversationId);
                return;
            }

            var ownsConversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .AnyAsync(cancellationToken);
            if (!ownsConversation)
                return;

            var latest = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.ConversationId == conversationId && w.Origin == "Generated" && w.Name.ToLower() == file.Name.ToLower())
                .OrderByDescending(o => o.VersionNumber)
                .AsNoTracking()
                .FirstOrDefaultAsync();
            if (latest is not null && await IsSameContentAsync(latest, file.ContentType, bytes))
                return;

            var artifact = new ChatArtifact
            {
                ConversationId = conversationId,
                Name = file.Name,
                ContentType = file.ContentType,
                SizeBytes = bytes.Length,
                BlobPath = await StoreFileAsync(conversationId, file, bytes),
                Origin = "Generated",
                VersionNumber = (latest?.VersionNumber ?? 0) + 1,
                PreviousVersionId = latest?.Id,
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
            };

            await _unitOfWork.ChatArtifactRepo.InsertAsync(artifact);
            if (!await _unitOfWork.SaveAsync())
                _logger.LogError("Generated file {Name} for Conversation ID {conversationId} could not be saved.", file.Name, conversationId);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while storing generated file {Name} for Conversation ID {conversationId}", file.Name, conversationId);
        }
    }

    private async Task<ChatArtifact?> StoreSynthesizedFileAsync(Guid conversationId, SynthesizedChatFile file, CancellationToken cancellationToken = default)
    {
        try
        {
            if (file.Bytes.Length == 0 || file.Bytes.Length > ChatArtifactsHelpers.MaxFileBytes)
            {
                _logger.LogWarning("Generated file {Name} in Conversation ID {conversationId} is empty or over the size limit; not stored.", file.Name, conversationId);
                return null;
            }

            var ownsConversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .AnyAsync(cancellationToken);
            if (!ownsConversation)
                return null;

            var latest = await _unitOfWork.ChatArtifactRepo
                .GetByConditionAsync(w => w.ConversationId == conversationId && w.Origin == "Generated" && w.Name.ToLower() == file.Name.ToLower())
                .OrderByDescending(o => o.VersionNumber)
                .AsNoTracking()
                .FirstOrDefaultAsync();
            if (latest is not null && await IsSameContentAsync(latest, file.ContentType, file.Bytes))
                return latest;

            var artifact = new ChatArtifact
            {
                ConversationId = conversationId,
                Name = file.Name,
                ContentType = file.ContentType,
                SizeBytes = file.Bytes.Length,
                BlobPath = await StoreFileBytesAsync(conversationId, file.Name, file.ContentType, file.Bytes),
                Origin = "Generated",
                VersionNumber = (latest?.VersionNumber ?? 0) + 1,
                PreviousVersionId = latest?.Id,
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
            };

            await _unitOfWork.ChatArtifactRepo.InsertAsync(artifact);
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Generated file {Name} for Conversation ID {conversationId} could not be saved.", file.Name, conversationId);
                return null;
            }

            return artifact;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while storing generated file {Name} for Conversation ID {conversationId}", file.Name, conversationId);
            return null;
        }
    }

    private bool IsBlobStorageConfigured => !string.IsNullOrWhiteSpace(_environmentConfig.AzureBlobStorageConnectionString);

    // IMPORTANT NOTE: AzureBlobStorageService's constructor throws without a connection string, so it is resolved only once one is configured.
    private IAzureBlobStorageService BlobStorage => _serviceProvider.GetRequiredService<IAzureBlobStorageService>();

    private async Task<string> StoreFileAsync(Guid conversationId, GeneratedChatFile file, byte[] bytes)
    {
        return await StoreFileBytesAsync(conversationId, file.Name, file.ContentType, bytes);
    }

    private async Task<string> StoreFileBytesAsync(Guid conversationId, string name, string contentType, byte[] bytes)
    {
        if (!IsBlobStorageConfigured)
            return ToDataUrl(contentType, bytes);

        var blobName = $"{ChatArtifactsHelpers.BlobPrefix}{conversationId}/{Guid.NewGuid()}{Path.GetExtension(name)}";
        using var stream = new MemoryStream(bytes);
        await BlobStorage.UploadFileAsync(_currentTenantService.CurrentTenantContainerName, stream, blobName, contentType);
        return blobName;
    }

    private async Task<string> ReadBlobAsDataUrlAsync(string blobName, string contentType)
    {
        var download = await BlobStorage.DownloadFileAsync(_currentTenantService.CurrentTenantContainerName, blobName);
        await using var content = download.Content;
        using var buffer = new MemoryStream();
        await content.CopyToAsync(buffer);
        return ToDataUrl(contentType, buffer.ToArray());
    }

    private async Task<bool> IsSameContentAsync(ChatArtifact latest, string contentType, byte[] bytes)
    {
        if (latest.ContentType != contentType || latest.SizeBytes != bytes.Length)
            return false;

        var dataUrl = latest.BlobPath.StartsWith(ChatArtifactsHelpers.BlobPrefix, StringComparison.Ordinal)
            ? await ReadBlobAsDataUrlAsync(latest.BlobPath, latest.ContentType)
            : latest.BlobPath;
        var comma = dataUrl.IndexOf(',');
        return comma >= 0
            && dataUrl[..comma].EndsWith(";base64", StringComparison.OrdinalIgnoreCase)
            && Convert.FromBase64String(dataUrl[(comma + 1)..]).AsSpan().SequenceEqual(bytes);
    }

    private static string ToDataUrl(string contentType, byte[] bytes) =>
        IsTextContentType(contentType)
            ? $"data:{contentType};charset=utf-8;base64,{Convert.ToBase64String(bytes)}"
            : $"data:{contentType};base64,{Convert.ToBase64String(bytes)}";

    private static bool IsTextContentType(string contentType) =>
        contentType.StartsWith("text/", StringComparison.OrdinalIgnoreCase) ||
        contentType.Equals("application/json", StringComparison.OrdinalIgnoreCase) ||
        contentType.Equals("application/xml", StringComparison.OrdinalIgnoreCase) ||
        contentType.Equals("image/svg+xml", StringComparison.OrdinalIgnoreCase);

    private async Task DeleteBlobsAsync(IEnumerable<ChatArtifact> artifacts)
    {
        foreach (var artifact in artifacts.Where(a => a.BlobPath.StartsWith(ChatArtifactsHelpers.BlobPrefix, StringComparison.Ordinal)))
        {
            try
            {
                await BlobStorage.DeleteFileAsync(_currentTenantService.CurrentTenantContainerName, artifact.BlobPath);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Blob {BlobPath} of deleted chat artifact {chatArtifactId} could not be removed.", artifact.BlobPath, artifact.Id);
            }
        }
    }
}
