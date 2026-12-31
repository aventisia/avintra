namespace AccountsAPIs.DTOs;

/// <summary>
/// Represents the identity fields of a user provisioned when a tenant is created.
/// </summary>
public class TenantProvisioningUserDto
{
    /// <summary>
    /// Gets or sets the first name of the user. Max-50.
    /// </summary>
    [StringLength(50)]
    public required string FirstName { get; set; }

    /// <summary>
    /// Gets or sets the last name of the user. Max-50.
    /// </summary>
    [StringLength(50)]
    public required string LastName { get; set; }

    /// <summary>
    /// Gets or sets the email/username of the user. Max-254.
    /// </summary>
    [StringLength(254)]
    public required string Email { get; set; }
}
