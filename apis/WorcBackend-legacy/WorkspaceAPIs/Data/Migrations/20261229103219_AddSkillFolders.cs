using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddSkillFolders : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<Guid>(
                name: "FolderId",
                table: "ai_Skills",
                type: "uuid",
                nullable: true);

            migrationBuilder.CreateTable(
                name: "ai_SkillFolders",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    TenantId = table.Column<Guid>(type: "uuid", nullable: false),
                    IsGlobal = table.Column<bool>(type: "boolean", nullable: false),
                    Name = table.Column<string>(type: "character varying(50)", maxLength: 50, nullable: false),
                    Description = table.Column<string>(type: "character varying(250)", maxLength: 250, nullable: true),
                    Color = table.Column<string>(type: "character varying(20)", maxLength: 20, nullable: true),
                    CreatedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    LastModifiedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    LastModifiedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    IsDisabled = table.Column<bool>(type: "boolean", nullable: false),
                    xmin = table.Column<uint>(type: "xid", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ai_SkillFolders", x => x.Id);
                    table.ForeignKey(
                        name: "FK_ai_SkillFolders_user_WorkspaceUsers_CreatedByUserId",
                        column: x => x.CreatedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                    table.ForeignKey(
                        name: "FK_ai_SkillFolders_user_WorkspaceUsers_LastModifiedByUserId",
                        column: x => x.LastModifiedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.Sql("""
                CREATE UNIQUE INDEX "IX_ai_SkillFolders_Global_Name" ON "ai_SkillFolders" (lower("Name")) WHERE "IsGlobal" = true;
                """);

            migrationBuilder.Sql("""
                CREATE UNIQUE INDEX "IX_ai_SkillFolders_TenantId_Name" ON "ai_SkillFolders" ("TenantId", lower("Name")) WHERE "IsGlobal" = false;
                """);

            migrationBuilder.CreateIndex(
                name: "IX_ai_Skills_FolderId",
                table: "ai_Skills",
                column: "FolderId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_SkillFolders_CreatedByUserId",
                table: "ai_SkillFolders",
                column: "CreatedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_SkillFolders_LastModifiedByUserId",
                table: "ai_SkillFolders",
                column: "LastModifiedByUserId");

            migrationBuilder.AddForeignKey(
                name: "FK_ai_Skills_ai_SkillFolders_FolderId",
                table: "ai_Skills",
                column: "FolderId",
                principalTable: "ai_SkillFolders",
                principalColumn: "Id",
                onDelete: ReferentialAction.SetNull);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropForeignKey(
                name: "FK_ai_Skills_ai_SkillFolders_FolderId",
                table: "ai_Skills");

            migrationBuilder.DropTable(
                name: "ai_SkillFolders");

            migrationBuilder.DropIndex(
                name: "IX_ai_Skills_FolderId",
                table: "ai_Skills");

            migrationBuilder.DropColumn(
                name: "FolderId",
                table: "ai_Skills");
        }
    }
}
