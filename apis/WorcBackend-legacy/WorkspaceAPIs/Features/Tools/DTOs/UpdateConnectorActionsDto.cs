namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Replaces the actions and approval modes of a connector.
/// </summary>
public class UpdateConnectorActionsDto
{
    /// <summary>
    /// Gets or sets the actions the connector may run.
    /// </summary>
    public List<ConnectorActionDto> Actions { get; set; } = [];
}
