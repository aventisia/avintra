namespace WorkspaceAPIs.Services;

/// <summary>
/// Manages the tools a user has added to their Home chat connector catalog.
/// </summary>
public interface IUserToolService
{
    /// <summary>
    /// Gets the tools the user can add, with their catalog and credential state.
    /// </summary>
    /// <param name="addedOnly">When <c>true</c>, returns only tools already in the catalog.</param>
    Task<ServiceResponse<IEnumerable<ConnectorToolDto>>> GetConnectorsAsync(bool addedOnly = false);

    /// <summary>
    /// Adds a tool to the user's catalog, or reactivates a removed entry.
    /// </summary>
    Task<ServiceResponse<ConnectorToolDto>> AddConnectorAsync(AddConnectorDto addConnectorDto);

    /// <summary>
    /// Adds or reconnects a personal connector through the server-owned connection flow.
    /// </summary>
    Task<ServiceResponse<ConnectorConnectionDto>> ConnectConnectorAsync(ConnectConnectorDto connectConnectorDto);

    /// <summary>
    /// Retrieves and finalizes the connection state for a personal connector.
    /// </summary>
    Task<ServiceResponse<ConnectorConnectionDto>> GetConnectorConnectionAsync(Guid userToolId);

    /// <summary>
    /// Disconnects a personal connector and removes its personal credential.
    /// </summary>
    Task<ServiceResponse<bool>> DisconnectConnectorAsync(Guid userToolId);

    /// <summary>
    /// Removes a tool from the user's catalog without deleting its credential.
    /// </summary>
    Task<ServiceResponse<bool>> RemoveConnectorAsync(Guid userToolId);

    /// <summary>
    /// Replaces the actions and approval modes of a catalog entry.
    /// </summary>
    Task<ServiceResponse<ConnectorToolDto>> UpdateConnectorActionsAsync(Guid userToolId, UpdateConnectorActionsDto updateConnectorActionsDto);

    /// <summary>
    /// Re-checks the requested catalog entries and returns those Home chat may call this turn.
    /// </summary>
    Task<IReadOnlyList<ResolvedConnectorTool>> ResolveHomeChatConnectorsAsync(
        IEnumerable<Guid>? connectorIds,
        IEnumerable<Guid>? mentionedConnectorIds);
}
