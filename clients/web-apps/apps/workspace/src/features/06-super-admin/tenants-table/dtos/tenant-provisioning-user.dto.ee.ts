/**
 * Represents the identity fields of a user provisioned when a tenant is created.
 */
export interface TenantProvisioningUserDto {
  /**
   * Gets or sets the first name of the user. Max-50.
   */
  firstName: string;

  /**
   * Gets or sets the last name of the user. Max-50.
   */
  lastName: string;

  /**
   * Gets or sets the email/username of the user. Max-254.
   */
  email: string;
}
