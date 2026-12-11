using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddTenantSkillOptOut : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "ai_TenantSkills",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    TenantId = table.Column<Guid>(type: "uuid", nullable: false),
                    SkillId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    xmin = table.Column<uint>(type: "xid", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ai_TenantSkills", x => x.Id);
                    table.ForeignKey(
                        name: "FK_ai_TenantSkills_ai_Skills_SkillId",
                        column: x => x.SkillId,
                        principalTable: "ai_Skills",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_ai_TenantSkills_user_WorkspaceUsers_CreatedByUserId",
                        column: x => x.CreatedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "IX_ai_TenantSkills_CreatedByUserId",
                table: "ai_TenantSkills",
                column: "CreatedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_TenantSkills_SkillId",
                table: "ai_TenantSkills",
                column: "SkillId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_TenantSkills_TenantId_SkillId",
                table: "ai_TenantSkills",
                columns: new[] { "TenantId", "SkillId" },
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "ai_TenantSkills");
        }
    }
}
