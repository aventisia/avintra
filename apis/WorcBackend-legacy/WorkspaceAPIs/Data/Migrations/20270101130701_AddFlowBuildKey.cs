using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddFlowBuildKey : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "BuildKey",
                table: "agent_Flows",
                type: "character varying(64)",
                maxLength: 64,
                nullable: true);

            migrationBuilder.CreateIndex(
                name: "IX_agent_Flows_TenantId_CreatedByUserId_BuildKey",
                table: "agent_Flows",
                columns: new[] { "TenantId", "CreatedByUserId", "BuildKey" },
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropIndex(
                name: "IX_agent_Flows_TenantId_CreatedByUserId_BuildKey",
                table: "agent_Flows");

            migrationBuilder.DropColumn(
                name: "BuildKey",
                table: "agent_Flows");
        }
    }
}
