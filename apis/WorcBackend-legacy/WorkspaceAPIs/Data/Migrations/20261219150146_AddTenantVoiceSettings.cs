using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddTenantVoiceSettings : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "ai_TenantVoiceSettings",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    TenantId = table.Column<Guid>(type: "uuid", nullable: false),
                    DictationEnabled = table.Column<bool>(type: "boolean", nullable: false),
                    DictationProviderType = table.Column<string>(type: "text", nullable: true),
                    DictationModelId = table.Column<string>(type: "character varying(255)", maxLength: 255, nullable: true),
                    DictationCredentialId = table.Column<Guid>(type: "uuid", nullable: true),
                    DictationUsesPlatformCredits = table.Column<bool>(type: "boolean", nullable: false),
                    ReadAloudEnabled = table.Column<bool>(type: "boolean", nullable: false),
                    ReadAloudProviderType = table.Column<string>(type: "text", nullable: true),
                    ReadAloudModelId = table.Column<string>(type: "character varying(255)", maxLength: 255, nullable: true),
                    ReadAloudCredentialId = table.Column<Guid>(type: "uuid", nullable: true),
                    ReadAloudVoiceId = table.Column<string>(type: "character varying(255)", maxLength: 255, nullable: true),
                    CreatedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    LastModifiedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    LastModifiedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    IsDisabled = table.Column<bool>(type: "boolean", nullable: false),
                    xmin = table.Column<uint>(type: "xid", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ai_TenantVoiceSettings", x => x.Id);
                    table.ForeignKey(
                        name: "FK_ai_TenantVoiceSettings_user_WorkspaceUsers_CreatedByUserId",
                        column: x => x.CreatedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                    table.ForeignKey(
                        name: "FK_ai_TenantVoiceSettings_user_WorkspaceUsers_LastModifiedByUs~",
                        column: x => x.LastModifiedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.CreateIndex(
                name: "IX_ai_TenantVoiceSettings_CreatedByUserId",
                table: "ai_TenantVoiceSettings",
                column: "CreatedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_TenantVoiceSettings_LastModifiedByUserId",
                table: "ai_TenantVoiceSettings",
                column: "LastModifiedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_TenantVoiceSettings_TenantId",
                table: "ai_TenantVoiceSettings",
                column: "TenantId",
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "ai_TenantVoiceSettings");
        }
    }
}
