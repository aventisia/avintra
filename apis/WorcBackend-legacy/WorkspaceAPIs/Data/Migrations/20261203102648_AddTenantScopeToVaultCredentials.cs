using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddTenantScopeToVaultCredentials : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "Scope",
                table: "vault_Credentials",
                type: "text",
                nullable: false,
                defaultValue: "Space");

            migrationBuilder.CreateIndex(
                name: "IX_vault_Credentials_TenantId_Name_TenantScope",
                table: "vault_Credentials",
                columns: new[] { "TenantId", "Name" },
                unique: true,
                filter: "\"Scope\" = 'Tenant'");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("DELETE FROM \"vault_Credentials\" WHERE \"Scope\" = 'Tenant';");

            migrationBuilder.DropIndex(
                name: "IX_vault_Credentials_TenantId_Name_TenantScope",
                table: "vault_Credentials");

            migrationBuilder.DropColumn(
                name: "Scope",
                table: "vault_Credentials");
        }
    }
}
