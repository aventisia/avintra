namespace WorkspaceAPIs.Services;

/// <summary>
/// Defines the contract for storing code sandbox run entries and reading a workspace's audit trail.
/// </summary>
public interface ICodeAuditService
{
    /// <summary>
    /// Stores one code sandbox run under the caller's workspace and user.
    /// </summary>
    Task<ServiceResponse<CodeAuditEntryCreatedDto>> InsertCodeAuditEntryAsync(InsertCodeAuditEntryDto insertCodeAuditEntryDto);

    /// <summary>
    /// Retrieves a filtered page of the workspace's code audit entries, newest first.
    /// </summary>
    Task<ServiceResponse<CodeAuditEntryPageDto>> GetCodeAuditEntriesAsync(CodeAuditFilterDto codeAuditFilterDto);

    /// <summary>
    /// Retrieves one code audit entry with its redacted code.
    /// </summary>
    Task<ServiceResponse<CodeAuditEntryDetailDto>> GetCodeAuditEntryAsync(Guid entryId);

    /// <summary>
    /// Retrieves conversations that have code audit entries, for the conversation filter.
    /// </summary>
    Task<ServiceResponse<IEnumerable<CodeAuditConversationOptionDto>>> GetCodeAuditConversationsAsync(string? query);

    /// <summary>
    /// Retrieves the workspace's code audit retention period.
    /// </summary>
    Task<ServiceResponse<CodeAuditRetentionDto>> GetCodeAuditRetentionAsync();

    /// <summary>
    /// Validates and saves the workspace's code audit retention period.
    /// </summary>
    Task<ServiceResponse<CodeAuditRetentionDto>> UpdateCodeAuditRetentionAsync(CodeAuditRetentionUpdateDto codeAuditRetentionUpdateDto);

    /// <summary>
    /// Exports the filtered code audit entries as a CSV file.
    /// </summary>
    Task<ServiceResponse<FileStreamResult>> ExportCodeAuditEntriesAsync(CodeAuditFilterDto codeAuditFilterDto);
}
