namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A vault credential offered in a picker.
/// </summary>
public class VaultCredentialSelectOption : SelectOption
{
    /// <summary>
    /// Gets or sets the credential type name, which decides the option's brand icon.
    /// </summary>
    public required string Type { get; set; }
}
