using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class ReclassifyBlockToAgent : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("UPDATE \"agent_Flows\" SET \"Type\" = 'Agent' WHERE \"Type\" = 'Block';");
            migrationBuilder.Sql("UPDATE \"agent_FlowTemplates\" SET \"Type\" = 'Agent' WHERE \"Type\" = 'Block';");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // IMPORTANT NOTE: reclassification is one-way; converted rows are
            // indistinguishable from native Agent rows, so Down stays empty.
        }
    }
}
