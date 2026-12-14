using System;
using System.Text.Json;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddUserConnectors : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropIndex(
                name: "IX_vault_Credentials_TenantId_SpaceId_EnvType_Name",
                table: "vault_Credentials");

            migrationBuilder.AddColumn<bool>(
                name: "IsActive",
                table: "ai_PlatformTools",
                type: "boolean",
                nullable: false,
                defaultValue: true);

            migrationBuilder.CreateTable(
                name: "ai_UserTools",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    TenantId = table.Column<Guid>(type: "uuid", nullable: false),
                    UserId = table.Column<Guid>(type: "uuid", nullable: false),
                    PlatformToolId = table.Column<Guid>(type: "uuid", nullable: true),
                    ToolId = table.Column<Guid>(type: "uuid", nullable: true),
                    CredentialId = table.Column<Guid>(type: "uuid", nullable: true),
                    Actions = table.Column<JsonDocument>(type: "jsonb", nullable: true),
                    IsActive = table.Column<bool>(type: "boolean", nullable: false),
                    CreatedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    xmin = table.Column<uint>(type: "xid", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ai_UserTools", x => x.Id);
                    table.ForeignKey(
                        name: "FK_ai_UserTools_ai_PlatformTools_PlatformToolId",
                        column: x => x.PlatformToolId,
                        principalTable: "ai_PlatformTools",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_ai_UserTools_ai_Tools_ToolId",
                        column: x => x.ToolId,
                        principalTable: "ai_Tools",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_ai_UserTools_user_WorkspaceUsers_CreatedByUserId",
                        column: x => x.CreatedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                    table.ForeignKey(
                        name: "FK_ai_UserTools_user_WorkspaceUsers_UserId",
                        column: x => x.UserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_ai_UserTools_vault_Credentials_CredentialId",
                        column: x => x.CredentialId,
                        principalTable: "vault_Credentials",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.SetNull);
                });

            migrationBuilder.CreateIndex(
                name: "IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope",
                table: "vault_Credentials",
                columns: new[] { "TenantId", "CreatedByUserId", "Name" },
                unique: true,
                filter: "\"Scope\" = 'User'");

            migrationBuilder.CreateIndex(
                name: "IX_vault_Credentials_TenantId_SpaceId_EnvType_Name",
                table: "vault_Credentials",
                columns: new[] { "TenantId", "SpaceId", "EnvType", "Name" },
                unique: true,
                filter: "\"Scope\" = 'Space'");

            migrationBuilder.CreateIndex(
                name: "IX_ai_UserTools_CreatedByUserId",
                table: "ai_UserTools",
                column: "CreatedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_UserTools_CredentialId",
                table: "ai_UserTools",
                column: "CredentialId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_UserTools_PlatformToolId",
                table: "ai_UserTools",
                column: "PlatformToolId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_UserTools_ToolId",
                table: "ai_UserTools",
                column: "ToolId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_UserTools_UserId_PlatformToolId",
                table: "ai_UserTools",
                columns: new[] { "UserId", "PlatformToolId" },
                unique: true,
                filter: "\"PlatformToolId\" IS NOT NULL");

            migrationBuilder.CreateIndex(
                name: "IX_ai_UserTools_UserId_ToolId",
                table: "ai_UserTools",
                columns: new[] { "UserId", "ToolId" },
                unique: true,
                filter: "\"ToolId\" IS NOT NULL");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "ai_UserTools");

            migrationBuilder.DropIndex(
                name: "IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope",
                table: "vault_Credentials");

            migrationBuilder.DropIndex(
                name: "IX_vault_Credentials_TenantId_SpaceId_EnvType_Name",
                table: "vault_Credentials");

            migrationBuilder.DropColumn(
                name: "IsActive",
                table: "ai_PlatformTools");

            migrationBuilder.CreateIndex(
                name: "IX_vault_Credentials_TenantId_SpaceId_EnvType_Name",
                table: "vault_Credentials",
                columns: new[] { "TenantId", "SpaceId", "EnvType", "Name" },
                unique: true);
        }
    }
}
