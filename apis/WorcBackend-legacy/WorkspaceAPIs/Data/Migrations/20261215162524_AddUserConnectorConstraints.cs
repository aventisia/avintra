using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddUserConnectorConstraints : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddCheckConstraint(
                name: "CK_ai_UserTools_PlatformToolId_ToolId",
                table: "ai_UserTools",
                sql: "(\"PlatformToolId\" IS NOT NULL) <> (\"ToolId\" IS NOT NULL)");

            migrationBuilder.Sql(
                "DROP INDEX \"IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope\";" +
                "CREATE UNIQUE INDEX \"IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope\" " +
                "ON \"vault_Credentials\" (\"TenantId\", \"CreatedByUserId\", lower(\"Name\")) " +
                "WHERE \"Scope\" = 'User';");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropCheckConstraint(
                name: "CK_ai_UserTools_PlatformToolId_ToolId",
                table: "ai_UserTools");

            migrationBuilder.Sql(
                "DROP INDEX \"IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope\";" +
                "CREATE UNIQUE INDEX \"IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope\" " +
                "ON \"vault_Credentials\" (\"TenantId\", \"CreatedByUserId\", \"Name\") " +
                "WHERE \"Scope\" = 'User';");
        }
    }
}
