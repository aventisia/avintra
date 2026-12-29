namespace WorkspaceAPIs.Services;

public interface IChatAutomationsService
{
    /// <summary>
    /// Retrieves list of the conversation's automations.
    /// </summary>
    Task<ServiceResponse<IEnumerable<ChatAutomationDto>>> GetChatAutomationsAsync(Guid conversationId, string accessToken);

    /// <summary>
    /// Retrieves what the LLM Pipeline needs to run an automation.
    /// </summary>
    Task<ServiceResponse<ChatAutomationRunContextDto>> GetChatAutomationRunContextAsync(Guid chatAutomationId);

    /// <summary>
    /// Retrieves one Latest run file of an automation.
    /// </summary>
    Task<ServiceResponse<ChatAutomationRunContentDto>> GetChatAutomationRunFileAsync(Guid chatAutomationId, string outputName, string accessToken);

    /// <summary>
    /// Inserts a new chat automation, replacing any that covers the same files.
    /// </summary>
    Task<ServiceResponse<ChatAutomationDto>> InsertChatAutomationAsync(InsertChatAutomationDto insertChatAutomationDto);

    /// <summary>
    /// Runs an automation on current data.
    /// </summary>
    Task<ServiceResponse<ChatAutomationRunDto>> RunChatAutomationAsync(Guid chatAutomationId, string accessToken);

    /// <summary>
    /// Follows a chat file rename in the automations that cover it.
    /// </summary>
    Task RenameFileAsync(Guid conversationId, string oldName, string newName);

    /// <summary>
    /// Drops deleted chat files from automations, and automations left without a file.
    /// </summary>
    Task PruneAsync(IReadOnlyCollection<Guid> conversationIds);
}
