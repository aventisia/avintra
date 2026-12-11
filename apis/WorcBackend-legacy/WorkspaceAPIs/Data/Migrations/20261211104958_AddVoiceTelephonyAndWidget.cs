using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddVoiceTelephonyAndWidget : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "VoiceSource",
                table: "run_Conversations",
                type: "text",
                nullable: false,
                defaultValue: "Studio");

            migrationBuilder.AddColumn<string>(
                name: "AllowedOrigins",
                table: "run_ApiKeys",
                type: "jsonb",
                nullable: false,
                defaultValueSql: "'[]'::jsonb");

            migrationBuilder.AddColumn<Guid>(
                name: "FlowId",
                table: "run_ApiKeys",
                type: "uuid",
                nullable: true);

            migrationBuilder.CreateTable(
                name: "run_TelephonyPhoneNumbers",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    TenantId = table.Column<Guid>(type: "uuid", nullable: false),
                    PhoneNumber = table.Column<string>(type: "character varying(20)", maxLength: 20, nullable: false),
                    FlowId = table.Column<Guid>(type: "uuid", nullable: true),
                    VoiceUrlApplied = table.Column<bool>(type: "boolean", nullable: false),
                    CreatedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    LastModifiedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    LastModifiedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    IsDisabled = table.Column<bool>(type: "boolean", nullable: false),
                    xmin = table.Column<uint>(type: "xid", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_run_TelephonyPhoneNumbers", x => x.Id);
                    table.ForeignKey(
                        name: "FK_run_TelephonyPhoneNumbers_user_WorkspaceUsers_CreatedByUser~",
                        column: x => x.CreatedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_run_TelephonyPhoneNumbers_user_WorkspaceUsers_LastModifiedB~",
                        column: x => x.LastModifiedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateTable(
                name: "run_TenantTelephonySettings",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    TenantId = table.Column<Guid>(type: "uuid", nullable: false),
                    TwilioCredentialId = table.Column<Guid>(type: "uuid", nullable: false),
                    CallerIdNumber = table.Column<string>(type: "character varying(20)", maxLength: 20, nullable: false),
                    SipDomain = table.Column<string>(type: "character varying(200)", maxLength: 200, nullable: false),
                    SipFromNumber = table.Column<string>(type: "character varying(20)", maxLength: 20, nullable: false),
                    CreatedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    LastModifiedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    LastModifiedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    IsDisabled = table.Column<bool>(type: "boolean", nullable: false),
                    xmin = table.Column<uint>(type: "xid", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_run_TenantTelephonySettings", x => x.Id);
                    table.ForeignKey(
                        name: "FK_run_TenantTelephonySettings_user_WorkspaceUsers_CreatedByUs~",
                        column: x => x.CreatedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_run_TenantTelephonySettings_user_WorkspaceUsers_LastModifie~",
                        column: x => x.LastModifiedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateTable(
                name: "run_TelephonyMenuOptions",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    TenantId = table.Column<Guid>(type: "uuid", nullable: false),
                    PhoneNumberId = table.Column<Guid>(type: "uuid", nullable: false),
                    Digits = table.Column<string>(type: "character varying(1)", maxLength: 1, nullable: false),
                    FlowId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    LastModifiedByUserId = table.Column<Guid>(type: "uuid", nullable: false),
                    LastModifiedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    IsDisabled = table.Column<bool>(type: "boolean", nullable: false),
                    xmin = table.Column<uint>(type: "xid", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_run_TelephonyMenuOptions", x => x.Id);
                    table.ForeignKey(
                        name: "FK_run_TelephonyMenuOptions_run_TelephonyPhoneNumbers_PhoneNum~",
                        column: x => x.PhoneNumberId,
                        principalTable: "run_TelephonyPhoneNumbers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_run_TelephonyMenuOptions_user_WorkspaceUsers_CreatedByUserId",
                        column: x => x.CreatedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_run_TelephonyMenuOptions_user_WorkspaceUsers_LastModifiedBy~",
                        column: x => x.LastModifiedByUserId,
                        principalTable: "user_WorkspaceUsers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "IX_run_TelephonyMenuOptions_CreatedByUserId",
                table: "run_TelephonyMenuOptions",
                column: "CreatedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_run_TelephonyMenuOptions_LastModifiedByUserId",
                table: "run_TelephonyMenuOptions",
                column: "LastModifiedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_run_TelephonyMenuOptions_PhoneNumberId_Digits",
                table: "run_TelephonyMenuOptions",
                columns: new[] { "PhoneNumberId", "Digits" },
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_run_TelephonyPhoneNumbers_CreatedByUserId",
                table: "run_TelephonyPhoneNumbers",
                column: "CreatedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_run_TelephonyPhoneNumbers_LastModifiedByUserId",
                table: "run_TelephonyPhoneNumbers",
                column: "LastModifiedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_run_TelephonyPhoneNumbers_PhoneNumber",
                table: "run_TelephonyPhoneNumbers",
                column: "PhoneNumber",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_run_TelephonyPhoneNumbers_TenantId_FlowId",
                table: "run_TelephonyPhoneNumbers",
                columns: new[] { "TenantId", "FlowId" });

            migrationBuilder.CreateIndex(
                name: "IX_run_TenantTelephonySettings_CreatedByUserId",
                table: "run_TenantTelephonySettings",
                column: "CreatedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_run_TenantTelephonySettings_LastModifiedByUserId",
                table: "run_TenantTelephonySettings",
                column: "LastModifiedByUserId");

            migrationBuilder.CreateIndex(
                name: "IX_run_TenantTelephonySettings_TenantId",
                table: "run_TenantTelephonySettings",
                column: "TenantId",
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "run_TelephonyMenuOptions");

            migrationBuilder.DropTable(
                name: "run_TenantTelephonySettings");

            migrationBuilder.DropTable(
                name: "run_TelephonyPhoneNumbers");

            migrationBuilder.DropColumn(
                name: "VoiceSource",
                table: "run_Conversations");

            migrationBuilder.DropColumn(
                name: "AllowedOrigins",
                table: "run_ApiKeys");

            migrationBuilder.DropColumn(
                name: "FlowId",
                table: "run_ApiKeys");
        }
    }
}
