using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddSkillFileRunnableScript : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<bool>(
                name: "IsRunnable",
                table: "ai_SkillFiles",
                type: "boolean",
                nullable: false,
                defaultValue: false);

            migrationBuilder.AddColumn<string>(
                name: "RunnablePackages",
                table: "ai_SkillFiles",
                type: "character varying(500)",
                maxLength: 500,
                nullable: true);

            migrationBuilder.AddColumn<int>(
                name: "RunnableTimeoutSeconds",
                table: "ai_SkillFiles",
                type: "integer",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "IsRunnable",
                table: "ai_SkillFiles");

            migrationBuilder.DropColumn(
                name: "RunnablePackages",
                table: "ai_SkillFiles");

            migrationBuilder.DropColumn(
                name: "RunnableTimeoutSeconds",
                table: "ai_SkillFiles");
        }
    }
}
