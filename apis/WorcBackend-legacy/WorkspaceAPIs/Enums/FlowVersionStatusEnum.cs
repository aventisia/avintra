namespace WorkspaceAPIs.Enums;

/// <summary>
/// Represents the derived status of a flow version in list summaries.
/// </summary>
public enum FlowVersionStatusEnum
{
    /// <summary>
    /// The version is disabled, regardless of whether it was published.
    /// </summary>
    Disabled,

    /// <summary>
    /// The version is published and not disabled.
    /// </summary>
    Published,

    /// <summary>
    /// The version is unpublished.
    /// </summary>
    Draft
}
