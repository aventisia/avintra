namespace WorkspaceAPIs.Controllers;

[Route("code-audit")]
[ApiController]
[Authorize]
public class CodeAuditController : BaseApiController
{
    private readonly ICodeAuditService _codeAuditService;

    public CodeAuditController(ICodeAuditService codeAuditService)
    {
        _codeAuditService = codeAuditService;
    }

    /// <summary>
    /// Stores one code sandbox run under the caller's workspace and user when the LLM Pipeline signed the request.
    /// </summary>
    [HttpPost("entries")]
    [AllowVoiceWorker]
    [RequestSizeLimit(2 * 1024 * 1024)]
    public async Task<ActionResult<ServiceResponse<CodeAuditEntryCreatedDto>>> InsertCodeAuditEntry([FromBody] InsertCodeAuditEntryDto insertCodeAuditEntryDto)
    {
        return ResultHelper(await _codeAuditService.InsertCodeAuditEntryAsync(insertCodeAuditEntryDto));
    }

    /// <summary>
    /// Retrieves a filtered page of the workspace's code audit entries, newest first. Tenant admins only.
    /// </summary>
    [HttpGet("list")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<CodeAuditEntryPageDto>>> GetCodeAuditEntries([FromQuery] CodeAuditFilterDto codeAuditFilterDto)
    {
        return ResultHelper(await _codeAuditService.GetCodeAuditEntriesAsync(codeAuditFilterDto));
    }

    /// <summary>
    /// Retrieves one code audit entry with its redacted code. Tenant admins only.
    /// </summary>
    [HttpGet("{entryId:guid}")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<CodeAuditEntryDetailDto>>> GetCodeAuditEntry(Guid entryId)
    {
        return ResultHelper(await _codeAuditService.GetCodeAuditEntryAsync(entryId));
    }

    /// <summary>
    /// Retrieves conversations that have code audit entries, for the conversation filter. Tenant admins only.
    /// </summary>
    [HttpGet("conversations")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<CodeAuditConversationOptionDto>>>> GetCodeAuditConversations([FromQuery] string? query)
    {
        return ResultHelper(await _codeAuditService.GetCodeAuditConversationsAsync(query));
    }

    /// <summary>
    /// Retrieves the workspace's code audit retention period. Tenant admins only.
    /// </summary>
    [HttpGet("retention")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<CodeAuditRetentionDto>>> GetCodeAuditRetention()
    {
        return ResultHelper(await _codeAuditService.GetCodeAuditRetentionAsync());
    }

    /// <summary>
    /// Validates and saves the workspace's code audit retention period. Tenant admins only.
    /// </summary>
    [HttpPut("retention")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<CodeAuditRetentionDto>>> UpdateCodeAuditRetention([FromBody] CodeAuditRetentionUpdateDto codeAuditRetentionUpdateDto)
    {
        return ResultHelper(await _codeAuditService.UpdateCodeAuditRetentionAsync(codeAuditRetentionUpdateDto));
    }

    /// <summary>
    /// Exports the filtered code audit entries as a CSV file. Tenant admins only.
    /// </summary>
    [HttpPost("export")]
    [Authorize(Roles = "TA")]
    public async Task<IActionResult> ExportCodeAuditEntries([FromBody] CodeAuditFilterDto codeAuditFilterDto)
    {
        var exportedData = await _codeAuditService.ExportCodeAuditEntriesAsync(codeAuditFilterDto);
        if (exportedData.StatusCode == 200 && exportedData.Data != null)
        {
            Response.RegisterForDispose(exportedData.Data.FileStream);
            return exportedData.Data;
        }

        return ResultHelper(exportedData);
    }
}
