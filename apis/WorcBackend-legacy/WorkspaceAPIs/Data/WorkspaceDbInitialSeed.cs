using AspNetToolkit.Data;
using WorkspaceAPIs.Entities;
using WorkspaceAPIs.Enums;

namespace WorkspaceAPIs.Data;

public static class WorkspaceDbInitialSeed
{
    public async static Task<WebApplication> SeedInitialData(this WebApplication app)
    {
        using (var scope = app.Services.CreateScope())
        {
            using var _workspaceDbContext = scope.ServiceProvider.GetRequiredService<WorkspaceDbContext>();

            using var _tenantDbContext = scope.ServiceProvider.GetRequiredService<TenantDbContext>();

            var _loggerFactory = scope.ServiceProvider.GetRequiredService<ILoggerFactory>();
            var _logger = _loggerFactory.CreateLogger(nameof(WorkspaceDbInitialSeed));

            await ApplyMigrationsAsync(_workspaceDbContext);

            await SeedQueueMaximumRetryAttemptsAsync(_workspaceDbContext, _logger);

            await SeedEnabledModelsAsync(_workspaceDbContext, _logger);

            await SeedGeminiBuilderModelAsync(_workspaceDbContext, _tenantDbContext, _logger);

            // IMPORTANT NOTE: Camel tool seeding is now handled by the CamelStartupHostedService
            // (independent of the DB seed process). It seeds ALL connectors from the
            // harness catalog, superseding the old github/m365-only OpenAPI seeding.

            return app;
        }
    }

    private async static Task ApplyMigrationsAsync(WorkspaceDbContext workspaceDbContext)
    {
        try
        {
            Console.WriteLine("Info: Applying database migrations...");
            await workspaceDbContext.Database.MigrateAsync();
            Console.WriteLine("Info: Database migrations applied successfully.");
        }
        catch (Exception ex)
        {
            Console.WriteLine($"Error: An error occurred while applying database migrations: {ex.Message}");
            throw;
        }
    }

    private static async Task SeedEnabledModelsAsync(WorkspaceDbContext workspaceDbContext, ILogger logger)
    {
        var providers = await workspaceDbContext.TenantModelProviders
            .IgnoreQueryFilters()
            .ToListAsync();

        var providersToTransform = providers
            .Where(p => p.EnabledModels.Count == 0 && p.EnabledModelIds.Count > 0)
            .ToList();

        foreach (var provider in providersToTransform)
        {
            provider.EnabledModels = provider.EnabledModelIds
                .Where(id => !string.IsNullOrWhiteSpace(id))
                .Select(id => new EnabledModel { ModelId = id.Trim(), Capability = null })
                .GroupBy(m => m.ModelId, StringComparer.OrdinalIgnoreCase)
                .Select(g => g.First())
                .ToList();
        }

        if (providersToTransform.Count == 0)
        {
            return;
        }

        await workspaceDbContext.SaveChangesAsync();

        logger.LogInformation(
            "Seeded enabled models for {ProviderCount} tenant model providers.",
            providersToTransform.Count);
    }

    private static async Task SeedQueueMaximumRetryAttemptsAsync(WorkspaceDbContext workspaceDbContext, ILogger logger)
    {
        int DefaultMaximumRetryAttempts = 3;
        var queuesToUpdate = await workspaceDbContext.Queues
            .IgnoreQueryFilters()
            .Where(q => q.MaximumRetryAttempts == 0)
            .ToListAsync();

        if (queuesToUpdate.Count == 0)
        {
            return;
        }

        foreach (var queue in queuesToUpdate)
        {
            queue.MaximumRetryAttempts = DefaultMaximumRetryAttempts;
        }

        await workspaceDbContext.SaveChangesAsync();

        logger.LogInformation(
            "Updated MaximumRetryAttempts to {DefaultMaximumRetryAttempts} for {QueueCount} existing queues.",
            DefaultMaximumRetryAttempts,
            queuesToUpdate.Count);
    }

    private static async Task SeedGeminiBuilderModelAsync(
        WorkspaceDbContext workspaceDbContext,
        TenantDbContext tenantDbContext,
        ILogger logger)
    {
        // IMPORTANT NOTE: The Gemini builder model backfill is merge-only: existing provider rows keep their disabled state, credentials, and model casing.
        try
        {
            const string GeminiBuilderModelId = "gemini-3.1-flash-lite";

            var catalogTenantIds = await tenantDbContext.ReadOnlyTenants
                .Select(tenant => tenant.Id)
                .ToListAsync();

            var providerTenantIds = await workspaceDbContext.TenantModelProviders
                .IgnoreQueryFilters()
                .Select(provider => provider.TenantId)
                .Distinct()
                .ToListAsync();

            var tenantIds = catalogTenantIds
                .Union(providerTenantIds)
                .ToList();

            var geminiProviders = await workspaceDbContext.TenantModelProviders
                .IgnoreQueryFilters()
                .Where(provider => provider.ProviderType == LLMProviderTypesEnum.Gemini)
                .ToListAsync();

            var insertedCount = 0;
            var mergedCount = 0;
            var skippedCount = 0;

            foreach (var tenantId in tenantIds)
            {
                var tenantProviders = geminiProviders
                    .Where(provider => provider.TenantId == tenantId)
                    .ToList();

                if (tenantProviders.Count == 0)
                {
                    var attributionUserId = await workspaceDbContext.Users
                        .IgnoreQueryFilters()
                        .Where(user => user.TenantId == tenantId)
                        .Select(user => (Guid?)user.Id)
                        .FirstOrDefaultAsync();

                    if (attributionUserId is null)
                    {
                        skippedCount++;
                        logger.LogWarning(
                            "Skipped Gemini builder model seeding for tenant {TenantId}: no workspace user available for attribution.",
                            tenantId);
                        continue;
                    }

                    var now = DateTimeOffset.UtcNow;

                    await workspaceDbContext.TenantModelProviders.AddAsync(new TenantModelProvider
                    {
                        Id = Guid.NewGuid(),
                        TenantId = tenantId,
                        ProviderType = LLMProviderTypesEnum.Gemini,
                        CredentialId = null,
                        ProviderUrl = null,
                        IsDisabled = false,
                        EnabledModelIds = new List<string> { GeminiBuilderModelId },
                        EnabledModels = new List<EnabledModel>
                        {
                            new EnabledModel
                            {
                                ModelId = GeminiBuilderModelId,
                                Capability = ModelCapabilityEnum.Text.ToString(),
                            },
                        },
                        CreatedByUserId = attributionUserId.Value,
                        LastModifiedByUserId = attributionUserId.Value,
                        CreatedOn = now,
                        LastModifiedOn = now,
                    });

                    insertedCount++;
                    continue;
                }

                foreach (var provider in tenantProviders)
                {
                    if (provider.IsDisabled)
                        continue;

                    var hasModel = provider.EnabledModels
                        .Any(model => string.Equals(
                            model.ModelId?.Trim(),
                            GeminiBuilderModelId,
                            StringComparison.OrdinalIgnoreCase));

                    if (hasModel)
                        continue;

                    provider.EnabledModels = provider.EnabledModels
                        .Append(new EnabledModel
                        {
                            ModelId = GeminiBuilderModelId,
                            Capability = ModelCapabilityEnum.Text.ToString(),
                        })
                        .ToList();

                    mergedCount++;
                }
            }

            await workspaceDbContext.SaveChangesAsync();

            logger.LogInformation(
                "Gemini builder model seeding checked {TenantCount} tenants: inserted {InsertedCount}, merged {MergedCount}, skipped {SkippedCount}.",
                tenantIds.Count,
                insertedCount,
                mergedCount,
                skippedCount);
        }
        catch (Exception ex)
        {
            logger.LogError(ex, "Error seeding the Gemini builder model. Continuing startup.");
        }
    }
}
