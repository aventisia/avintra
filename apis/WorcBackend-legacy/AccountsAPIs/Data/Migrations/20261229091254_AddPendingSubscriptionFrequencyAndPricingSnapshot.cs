using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace AccountsAPIs.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddPendingSubscriptionFrequencyAndPricingSnapshot : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "PendingFrequency",
                table: "TenantSubscriptions",
                type: "text",
                nullable: true);

            migrationBuilder.AddColumn<Guid>(
                name: "PendingPlanId",
                table: "TenantSubscriptions",
                type: "uuid",
                nullable: true);

            migrationBuilder.AddColumn<decimal>(
                name: "PricedAmount",
                table: "BillingHistories",
                type: "numeric",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "PricedCurrency",
                table: "BillingHistories",
                type: "text",
                nullable: true);

            migrationBuilder.AddColumn<Guid>(
                name: "PricedPlanId",
                table: "BillingHistories",
                type: "uuid",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "PendingFrequency",
                table: "TenantSubscriptions");

            migrationBuilder.DropColumn(
                name: "PendingPlanId",
                table: "TenantSubscriptions");

            migrationBuilder.DropColumn(
                name: "PricedAmount",
                table: "BillingHistories");

            migrationBuilder.DropColumn(
                name: "PricedCurrency",
                table: "BillingHistories");

            migrationBuilder.DropColumn(
                name: "PricedPlanId",
                table: "BillingHistories");
        }
    }
}
