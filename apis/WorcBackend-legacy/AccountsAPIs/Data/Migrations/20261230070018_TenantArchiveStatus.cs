using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace AccountsAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class TenantArchiveStatus : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "ArchiveStatus",
                table: "Tenants",
                type: "text",
                nullable: false,
                defaultValue: "Active");

            migrationBuilder.AddColumn<DateTimeOffset>(
                name: "ArchivedOn",
                table: "Tenants",
                type: "timestamp with time zone",
                nullable: true);

            migrationBuilder.Sql(
                """
                UPDATE "Tenants"
                SET "ArchiveStatus" = 'Archived'
                WHERE "IsArchived" = TRUE;
                """);

            migrationBuilder.DropColumn(
                name: "IsArchived",
                table: "Tenants");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<bool>(
                name: "IsArchived",
                table: "Tenants",
                type: "boolean",
                nullable: false,
                defaultValue: false);

            migrationBuilder.Sql(
                """
                UPDATE "Tenants"
                SET "IsArchived" = TRUE
                WHERE "ArchiveStatus" IN ('Archived', 'Deleted');
                """);

            migrationBuilder.DropColumn(
                name: "ArchiveStatus",
                table: "Tenants");

            migrationBuilder.DropColumn(
                name: "ArchivedOn",
                table: "Tenants");
        }
    }
}
