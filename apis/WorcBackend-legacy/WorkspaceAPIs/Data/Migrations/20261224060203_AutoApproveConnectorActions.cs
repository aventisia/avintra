using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace WorkspaceAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AutoApproveConnectorActions : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(
                "UPDATE \"ai_UserTools\" ut SET \"Actions\" = legacy.\"Actions\" " +
                "FROM (" +
                "SELECT ut2.\"Id\", " +
                "jsonb_agg(jsonb_set(element.value, '{approval}', '\"auto\"'::jsonb, false) ORDER BY element.ordinality) AS \"Actions\" " +
                "FROM \"ai_UserTools\" ut2 " +
                "CROSS JOIN LATERAL jsonb_array_elements(" +
                "CASE WHEN jsonb_typeof(ut2.\"Actions\") = 'array' THEN ut2.\"Actions\" ELSE '[]'::jsonb END" +
                ") WITH ORDINALITY AS element(value, ordinality) " +
                "WHERE CASE WHEN jsonb_typeof(ut2.\"Actions\") = 'array' " +
                "THEN jsonb_array_length(ut2.\"Actions\") > 0 ELSE false END " +
                "GROUP BY ut2.\"Id\" " +
                "HAVING bool_and(CASE WHEN jsonb_typeof(element.value) = 'object' " +
                "THEN COALESCE(element.value->>'approval', '') = CASE " +
                "WHEN jsonb_typeof(element.value->'isReadOnly') = 'boolean' " +
                "THEN CASE WHEN (element.value->>'isReadOnly')::boolean THEN 'auto' ELSE 'human' END " +
                "ELSE 'human' END " +
                "ELSE false END) " +
                "AND bool_or(CASE WHEN jsonb_typeof(element.value) = 'object' " +
                "THEN element.value->>'approval' = 'human' ELSE false END)" +
                ") legacy WHERE ut.\"Id\" = legacy.\"Id\";");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(
                "UPDATE \"ai_UserTools\" ut SET \"Actions\" = (" +
                "SELECT jsonb_agg(jsonb_set(element.value, '{approval}', " +
                "CASE WHEN jsonb_typeof(element.value->'isReadOnly') = 'boolean' " +
                "AND (element.value->>'isReadOnly')::boolean THEN '\"auto\"'::jsonb ELSE '\"human\"'::jsonb END, false) " +
                "ORDER BY element.ordinality) " +
                "FROM jsonb_array_elements(ut.\"Actions\") WITH ORDINALITY AS element(value, ordinality)) " +
                "WHERE jsonb_typeof(ut.\"Actions\") = 'array' AND jsonb_array_length(ut.\"Actions\") > 0 " +
                "AND NOT EXISTS (" +
                "SELECT 1 FROM jsonb_array_elements(ut.\"Actions\") AS item(value) " +
                "WHERE jsonb_typeof(item.value) <> 'object' " +
                "OR COALESCE(item.value->>'approval', '') <> 'auto') " +
                "AND EXISTS (" +
                "SELECT 1 FROM jsonb_array_elements(ut.\"Actions\") AS item(value) " +
                "WHERE jsonb_typeof(item.value) = 'object' " +
                "AND NOT (jsonb_typeof(item.value->'isReadOnly') = 'boolean' " +
                "AND (item.value->>'isReadOnly')::boolean));");
        }
    }
}
