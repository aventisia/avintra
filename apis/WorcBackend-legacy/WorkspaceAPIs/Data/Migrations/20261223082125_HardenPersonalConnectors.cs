using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class HardenPersonalConnectors : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(
                "DO $$ DECLARE invalid_count integer; BEGIN " +
                "SELECT COUNT(*) INTO invalid_count FROM \"ai_UserTools\" ut " +
                "JOIN \"vault_Credentials\" vc ON vc.\"Id\" = ut.\"CredentialId\" " +
                "WHERE ut.\"CredentialId\" IS NOT NULL AND vc.\"Scope\" <> 'User'; " +
                "IF invalid_count > 0 THEN RAISE NOTICE 'Detaching % non-personal credential reference(s) from ai_UserTools.', invalid_count; END IF; " +
                "UPDATE \"ai_UserTools\" ut SET \"CredentialId\" = NULL " +
                "FROM \"vault_Credentials\" vc " +
                "WHERE ut.\"CredentialId\" = vc.\"Id\" AND vc.\"Scope\" <> 'User'; " +
                "END $$;");

            var nonOAuthTenantTypes = new HashSet<string>(StringComparer.Ordinal)
            {
                nameof(VaultCredentialTypesEnum.GoogleGemini),
                nameof(VaultCredentialTypesEnum.Twilio),
            };
            foreach (var providerName in Enum.GetNames<LLMProviderTypesEnum>())
            {
                if (Enum.TryParse<VaultCredentialTypesEnum>(providerName, ignoreCase: false, out var credentialType) &&
                    Enum.IsDefined(credentialType))
                {
                    nonOAuthTenantTypes.Add(credentialType.ToString());
                }
            }
            var nonOAuthTenantTypeList = string.Join(", ",
                nonOAuthTenantTypes.OrderBy(name => name, StringComparer.Ordinal)
                    .Select(name => "'" + name.Replace("'", "''") + "'"));
            migrationBuilder.Sql(
                "DO $$ DECLARE duplicate RECORD; BEGIN " +
                "FOR duplicate IN " +
                "SELECT \"TenantId\", \"Type\", COUNT(*) AS \"Count\" FROM \"vault_Credentials\" " +
                "WHERE \"Scope\" = 'Tenant' AND NOT \"IsDisabled\" AND \"Type\" NOT IN (" + nonOAuthTenantTypeList + ") " +
                "GROUP BY \"TenantId\", \"Type\" HAVING COUNT(*) > 1 " +
                "LOOP " +
                "RAISE EXCEPTION 'Duplicate enabled tenant OAuth apps must be resolved before migration: TenantId=%, Type=%, Count=%', duplicate.\"TenantId\", duplicate.\"Type\", duplicate.\"Count\"; " +
                "END LOOP; END $$;" +
                "CREATE UNIQUE INDEX \"IX_vault_Credentials_TenantId_Type_TenantOAuthApp\" " +
                "ON \"vault_Credentials\" (\"TenantId\", \"Type\") " +
                "WHERE \"Scope\" = 'Tenant' AND NOT \"IsDisabled\" AND \"Type\" NOT IN (" + nonOAuthTenantTypeList + ");");

            migrationBuilder.Sql(
                "DROP INDEX IF EXISTS \"IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope\";" +
                "DO $$ DECLARE duplicate RECORD; BEGIN " +
                "FOR duplicate IN " +
                "SELECT \"TenantId\", \"CreatedByUserId\", lower(\"Name\") AS \"Name\", COUNT(*) AS \"Count\" " +
                "FROM \"vault_Credentials\" " +
                "WHERE \"Scope\" = 'User' " +
                "GROUP BY \"TenantId\", \"CreatedByUserId\", lower(\"Name\") HAVING COUNT(*) > 1 " +
                "LOOP " +
                "RAISE EXCEPTION 'Duplicate personal credential names differ only by case: TenantId=%, UserId=%, Name=%, Count=%', duplicate.\"TenantId\", duplicate.\"CreatedByUserId\", duplicate.\"Name\", duplicate.\"Count\"; " +
                "END LOOP; END $$;" +
                "CREATE UNIQUE INDEX \"IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope\" " +
                "ON \"vault_Credentials\" (\"TenantId\", \"CreatedByUserId\", lower(\"Name\")) " +
                "WHERE \"Scope\" = 'User';");

            migrationBuilder.AddColumn<string>(
                name: "AuthMethod",
                table: "ai_UserTools",
                type: "character varying(32)",
                maxLength: 32,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "ConnectionErrorCode",
                table: "ai_UserTools",
                type: "character varying(64)",
                maxLength: 64,
                nullable: true);

            migrationBuilder.AddColumn<DateTimeOffset>(
                name: "ConnectionErrorOn",
                table: "ai_UserTools",
                type: "timestamp with time zone",
                nullable: true);

            migrationBuilder.AddColumn<Guid>(
                name: "SourceTenantCredentialId",
                table: "ai_UserTools",
                type: "uuid",
                nullable: true);

            migrationBuilder.CreateTable(
                name: "ai_ConnectorConnectAttempts",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    TenantId = table.Column<Guid>(type: "uuid", nullable: false),
                    UserId = table.Column<Guid>(type: "uuid", nullable: false),
                    UserToolId = table.Column<Guid>(type: "uuid", nullable: false),
                    AuthMethod = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: false),
                    SourceTenantCredentialId = table.Column<Guid>(type: "uuid", nullable: true),
                    PendingCredentialId = table.Column<Guid>(type: "uuid", nullable: true),
                    Status = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: false),
                    ConnectUrl = table.Column<string>(type: "character varying(2048)", maxLength: 2048, nullable: true),
                    ExpiresAt = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: true),
                    FailureCode = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: true),
                    AttemptCount = table.Column<int>(type: "integer", nullable: false),
                    WindowStartedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    LastAttemptOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: true),
                    CreatedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    UpdatedOn = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    xmin = table.Column<uint>(type: "xid", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ai_ConnectorConnectAttempts", x => x.Id);
                    table.ForeignKey(
                        name: "FK_ai_ConnectorConnectAttempts_ai_UserTools_UserToolId",
                        column: x => x.UserToolId,
                        principalTable: "ai_UserTools",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "IX_ai_UserTools_SourceTenantCredentialId",
                table: "ai_UserTools",
                column: "SourceTenantCredentialId");

            migrationBuilder.CreateIndex(
                name: "IX_ai_ConnectorConnectAttempts_UserToolId",
                table: "ai_ConnectorConnectAttempts",
                column: "UserToolId",
                unique: true);

            migrationBuilder.AddForeignKey(
                name: "FK_ai_UserTools_vault_Credentials_SourceTenantCredentialId",
                table: "ai_UserTools",
                column: "SourceTenantCredentialId",
                principalTable: "vault_Credentials",
                principalColumn: "Id",
                onDelete: ReferentialAction.SetNull);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropForeignKey(
                name: "FK_ai_UserTools_vault_Credentials_SourceTenantCredentialId",
                table: "ai_UserTools");

            migrationBuilder.DropTable(
                name: "ai_ConnectorConnectAttempts");

            migrationBuilder.DropIndex(
                name: "IX_ai_UserTools_SourceTenantCredentialId",
                table: "ai_UserTools");

            migrationBuilder.DropColumn(
                name: "AuthMethod",
                table: "ai_UserTools");

            migrationBuilder.DropColumn(
                name: "ConnectionErrorCode",
                table: "ai_UserTools");

            migrationBuilder.DropColumn(
                name: "ConnectionErrorOn",
                table: "ai_UserTools");

            migrationBuilder.DropColumn(
                name: "SourceTenantCredentialId",
                table: "ai_UserTools");

            migrationBuilder.Sql(
                "DROP INDEX IF EXISTS \"IX_vault_Credentials_TenantId_Type_TenantOAuthApp\";" +
                "DROP INDEX IF EXISTS \"IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope\";" +
                "CREATE UNIQUE INDEX \"IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope\" " +
                "ON \"vault_Credentials\" (\"TenantId\", \"CreatedByUserId\", lower(\"Name\")) " +
                "WHERE \"Scope\" = 'User';");
        }
    }
}
