using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddCodeAuditClientEntryId : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<Guid>(
                name: "ClientEntryId",
                table: "audit_CodeAuditEntries",
                type: "uuid",
                nullable: true);

            migrationBuilder.CreateIndex(
                name: "IX_audit_CodeAuditEntries_TenantId_ClientEntryId",
                table: "audit_CodeAuditEntries",
                columns: new[] { "TenantId", "ClientEntryId" },
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropIndex(
                name: "IX_audit_CodeAuditEntries_TenantId_ClientEntryId",
                table: "audit_CodeAuditEntries");

            migrationBuilder.DropColumn(
                name: "ClientEntryId",
                table: "audit_CodeAuditEntries");
        }
    }
}
