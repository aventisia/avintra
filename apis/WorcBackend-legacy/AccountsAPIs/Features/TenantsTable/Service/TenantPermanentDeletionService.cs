using System.Data.Common;
using Microsoft.EntityFrameworkCore.Storage;

namespace AccountsAPIs.Services;

public class TenantPermanentDeletionService : ITenantPermanentDeletionService
{
    private const string LegacyVoiceRecordingsContainerName = "voice-recordings";
    private static readonly TimeSpan ExternalPurgeTimeout = TimeSpan.FromSeconds(30);

    private readonly AccountsDbContext _accountsDbContext;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IAzureBlobStorageService _azureBlobStorageService;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ILogger<TenantPermanentDeletionService> _logger;

    public TenantPermanentDeletionService(
        AccountsDbContext accountsDbContext,
        IUnitOfWork unitOfWork,
        IAzureBlobStorageService azureBlobStorageService,
        IHttpClientFactory httpClientFactory,
        EnvironmentConfig environmentConfig,
        ILogger<TenantPermanentDeletionService> logger)
    {
        _accountsDbContext = accountsDbContext;
        _unitOfWork = unitOfWork;
        _azureBlobStorageService = azureBlobStorageService;
        _httpClientFactory = httpClientFactory;
        _environmentConfig = environmentConfig;
        _logger = logger;
    }

    public async Task<bool> PurgeTenantDataAsync(Guid tenantId, DateTimeOffset? dueAsOf = null)
    {
        _accountsDbContext.SuppressAudit = true;
        try
        {
            await using var transaction = await _accountsDbContext.Database.BeginTransactionAsync();
            await LockTenantRowAsync(tenantId);

            var tenant = await _accountsDbContext.Tenants
                .IgnoreQueryFilters()
                .AsNoTracking()
                .SingleOrDefaultAsync(t => t.Id == tenantId);

            if (tenant == null || !tenant.IsEditable || tenant.IsDefault || tenant.ArchiveStatus == TenantArchiveStatusEnum.Deleted)
                return false;

            if (dueAsOf.HasValue && !TenantsTableHelpers.IsDueForDeletion(tenant, dueAsOf.Value))
            {
                _logger.LogInformation(
                    "Skipping permanent deletion for tenant {TenantId}: it is no longer an archived tenant past its grace period.",
                    tenantId);
                return false;
            }

            var tenantUserIds = await _accountsDbContext.Users
                .IgnoreQueryFilters()
                .Where(u => u.TenantId == tenantId)
                .Select(u => u.Id)
                .ToListAsync();

            var survivorId = await FindSurvivorUserIdAsync(tenantId);
            if (survivorId == null)
            {
                _logger.LogError(
                    "Permanent deletion failed for tenant {TenantId}: no surviving non-tenant user exists to own repointed references.",
                    tenantId);
                return false;
            }

            if (!await PurgeExternalStoresAsync(tenant, tenantId))
            {
                return false;
            }

            await PurgeAccountsDataInTransactionAsync(tenant, tenantUserIds, survivorId.Value);

            var deletedName = await TenantsTableHelpers.BuildDeletedTenantNameAsync(_unitOfWork, tenant);
            var trackedTenant = await _accountsDbContext.Tenants
                .IgnoreQueryFilters()
                .SingleOrDefaultAsync(t => t.Id == tenantId);
            if (trackedTenant == null)
            {
                return false;
            }

            trackedTenant.Name = deletedName;
            trackedTenant.ArchiveStatus = TenantArchiveStatusEnum.Deleted;
            trackedTenant.LastModifiedOn = dueAsOf ?? DateTimeOffset.UtcNow;
            await _accountsDbContext.SaveChangesAsync();
            await transaction.CommitAsync();
            return true;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to permanently delete tenant {TenantId}.", tenantId);
            return false;
        }
        finally
        {
            _accountsDbContext.SuppressAudit = false;
        }
    }

    private async Task LockTenantRowAsync(Guid tenantId)
    {
        var connection = _accountsDbContext.Database.GetDbConnection();
        await using var command = connection.CreateCommand();
        command.Transaction = _accountsDbContext.Database.CurrentTransaction?.GetDbTransaction();
        command.CommandText = "SELECT \"Id\" FROM \"Tenants\" WHERE \"Id\" = @tenantId FOR UPDATE";
        var parameter = command.CreateParameter();
        parameter.ParameterName = "@tenantId";
        parameter.Value = tenantId;
        command.Parameters.Add(parameter);
        await command.ExecuteScalarAsync();
    }

    private async Task<Guid?> FindSurvivorUserIdAsync(Guid tenantId)
    {
        return await _accountsDbContext.Users
            .IgnoreQueryFilters()
            .Where(u => u.TenantId == null || u.TenantId != tenantId)
            .OrderByDescending(u => u.Tenant != null && u.Tenant.IsDefault)
            .ThenByDescending(u => u.IsDefault)
            .ThenBy(u => u.Id)
            .Select(u => (Guid?)u.Id)
            .FirstOrDefaultAsync();
    }

    private async Task<bool> PurgeExternalStoresAsync(Tenant tenant, Guid tenantId)
    {
        try
        {
            var workspacePurgeSucceeded = await CallWorkspacePurgeAsync(tenantId);
            if (!workspacePurgeSucceeded)
            {
                _logger.LogError("Workspace purge failed for tenant {TenantId}.", tenantId);
                return false;
            }

            if (!string.IsNullOrWhiteSpace(tenant.ContainerName))
            {
                var containerRemoved = await _azureBlobStorageService.RemoveContainerAsync(tenant.ContainerName);
                if (!containerRemoved)
                {
                    _logger.LogError(
                        "Failed to remove blob container {ContainerName} for tenant {TenantId}.",
                        tenant.ContainerName,
                        tenantId);
                    return false;
                }
            }

            var legacyRecordingsDeleted = await _azureBlobStorageService.DeleteBlobsByPrefixAsync(
                LegacyVoiceRecordingsContainerName,
                $"{tenantId}/");
            if (!legacyRecordingsDeleted)
            {
                _logger.LogError("Failed to remove legacy voice recordings for tenant {TenantId}.", tenantId);
                return false;
            }

            return true;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to purge external stores for tenant {TenantId}.", tenantId);
            return false;
        }
    }

    private async Task<bool> CallWorkspacePurgeAsync(Guid tenantId)
    {
        var workspaceBaseUrl = _environmentConfig.WorkspaceApiBaseUrl.TrimEnd('/');
        using var request = new HttpRequestMessage(HttpMethod.Delete, $"{workspaceBaseUrl}/api/internal/tenant");
        request.Headers.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue(
            "Bearer",
            TenantPurgeTokenUtil.CreateToken(_environmentConfig, tenantId));
        request.Content = new StringContent(
            JsonSerializer.Serialize(new { tenantId }),
            Encoding.UTF8,
            "application/json");

        var httpClient = _httpClientFactory.CreateClient();
        using var timeout = new CancellationTokenSource(ExternalPurgeTimeout);
        using var response = await httpClient.SendAsync(request, timeout.Token);
        if (!response.IsSuccessStatusCode)
        {
            var content = await response.Content.ReadAsStringAsync();
            _logger.LogError(
                "Workspace purge returned {StatusCode} for tenant {TenantId}: {Content}",
                (int)response.StatusCode,
                tenantId,
                content);
            return false;
        }

        return true;
    }

    private async Task PurgeAccountsDataInTransactionAsync(Tenant tenant, List<Guid> tenantUserIds, Guid survivorId)
    {
        var tenantId = tenant.Id;
        var tenantRoleIds = await _accountsDbContext.Roles
            .IgnoreQueryFilters()
            .Where(r => r.TenantId == tenantId)
            .Select(r => r.Id)
            .ToListAsync();
        var tenantEmails = await _accountsDbContext.Users
            .IgnoreQueryFilters()
            .Where(u => u.TenantId == tenantId)
            .Select(u => new { u.Email, u.UserName })
            .ToListAsync();
        var verificationAddresses = tenantEmails
            .SelectMany(u => new[] { u.Email, u.UserName })
            .Where(e => !string.IsNullOrWhiteSpace(e))
            .Select(e => e!)
            .Concat(await GetHistoricalAccountAddressesAsync(tenantUserIds))
            .Distinct()
            .ToList();

        var identityAuditLogIds = await FindIdentityAuditLogIdsAsync(tenantUserIds, tenantRoleIds);
        var entityIds = await CollectTenantEntityIdsAsync(tenantId, tenantUserIds, tenantRoleIds, verificationAddresses);

        await RepointReferencesToSurvivorAsync(tenantUserIds, survivorId);

        await _accountsDbContext.AuditLogs
            .Where(a => tenantUserIds.Contains(a.UserId)
                || entityIds.Contains(a.EntityId)
                || identityAuditLogIds.Contains(a.Id))
            .ExecuteDeleteAsync();

        if (verificationAddresses.Count > 0)
        {
            await _accountsDbContext.VerificationCodes
                .Where(v => verificationAddresses.Contains(v.Email))
                .ExecuteDeleteAsync();
        }

        if (tenantUserIds.Count > 0)
        {
            await _accountsDbContext.ActiveSessions
                .Where(s => tenantUserIds.Contains(s.UserId))
                .ExecuteDeleteAsync();
            await _accountsDbContext.SessionLogs
                .Where(s => tenantUserIds.Contains(s.UserId))
                .ExecuteDeleteAsync();
            await _accountsDbContext.ObsoletePwds
                .Where(o => tenantUserIds.Contains(o.UserId))
                .ExecuteDeleteAsync();
            await _accountsDbContext.UserClaims
                .Where(c => tenantUserIds.Contains(c.UserId))
                .ExecuteDeleteAsync();
            await _accountsDbContext.UserLogins
                .Where(l => tenantUserIds.Contains(l.UserId))
                .ExecuteDeleteAsync();
            await _accountsDbContext.UserTokens
                .Where(t => tenantUserIds.Contains(t.UserId))
                .ExecuteDeleteAsync();
            await _accountsDbContext.UserRoles
                .Where(ur => tenantUserIds.Contains(ur.UserId) || tenantRoleIds.Contains(ur.RoleId))
                .ExecuteDeleteAsync();
        }
        else if (tenantRoleIds.Count > 0)
        {
            await _accountsDbContext.UserRoles
                .Where(ur => tenantRoleIds.Contains(ur.RoleId))
                .ExecuteDeleteAsync();
        }

        if (tenantRoleIds.Count > 0)
        {
            await _accountsDbContext.RolePermissions
                .Where(rp => tenantRoleIds.Contains(rp.AccountRoleId))
                .ExecuteDeleteAsync();
            await _accountsDbContext.RoleClaims
                .Where(rc => tenantRoleIds.Contains(rc.RoleId))
                .ExecuteDeleteAsync();
        }

        await _accountsDbContext.PaymentHistories
            .IgnoreQueryFilters()
            .Where(p => p.TenantId == tenantId)
            .ExecuteDeleteAsync();
        await _accountsDbContext.PaymentMethods
            .IgnoreQueryFilters()
            .Where(p => p.TenantId == tenantId)
            .ExecuteDeleteAsync();
        await _accountsDbContext.BillingHistories
            .IgnoreQueryFilters()
            .Where(b => b.TenantId == tenantId)
            .ExecuteDeleteAsync();
        await _accountsDbContext.BillingDetails
            .IgnoreQueryFilters()
            .Where(b => b.TenantId == tenantId)
            .ExecuteDeleteAsync();
        await _accountsDbContext.TenantCredits
            .IgnoreQueryFilters()
            .Where(c => c.TenantId == tenantId)
            .ExecuteDeleteAsync();
        await _accountsDbContext.CreditUsages
            .IgnoreQueryFilters()
            .Where(c => c.TenantId == tenantId || (c.UsedByUserId.HasValue && tenantUserIds.Contains(c.UsedByUserId.Value)))
            .ExecuteDeleteAsync();
        await _accountsDbContext.ByokUsages
            .IgnoreQueryFilters()
            .Where(b => b.TenantId == tenantId || (b.UsedByUserId.HasValue && tenantUserIds.Contains(b.UsedByUserId.Value)))
            .ExecuteDeleteAsync();
        await _accountsDbContext.TenantSubscriptions
            .IgnoreQueryFilters()
            .Where(s => s.TenantId == tenantId)
            .ExecuteDeleteAsync();
        await _accountsDbContext.SpaceUsers
            .IgnoreQueryFilters()
            .Where(s => s.TenantId == tenantId)
            .ExecuteDeleteAsync();
        await _accountsDbContext.AppIntegrations
            .IgnoreQueryFilters()
            .Where(a => a.TenantId == tenantId)
            .ExecuteDeleteAsync();
        await _accountsDbContext.Spaces
            .IgnoreQueryFilters()
            .Where(s => s.TenantId == tenantId)
            .ExecuteDeleteAsync();

        await _accountsDbContext.Roles
            .IgnoreQueryFilters()
            .Where(r => r.TenantId == tenantId)
            .ExecuteDeleteAsync();
        await _accountsDbContext.Users
            .IgnoreQueryFilters()
            .Where(u => u.TenantId == tenantId)
            .ExecuteDeleteAsync();
    }

    private async Task<List<string>> GetHistoricalAccountAddressesAsync(List<Guid> tenantUserIds)
    {
        if (tenantUserIds.Count == 0)
        {
            return [];
        }

        var changesList = await _accountsDbContext.AuditLogs
            .Where(a => a.EntityName == nameof(AccountUser)
                && tenantUserIds.Contains(a.EntityId)
                && a.Changes != null)
            .Select(a => a.Changes!)
            .ToListAsync();

        var addresses = new HashSet<string>(StringComparer.Ordinal);
        foreach (var changes in changesList)
        {
            try
            {
                using var document = JsonDocument.Parse(changes);
                if (document.RootElement.ValueKind != JsonValueKind.Object)
                {
                    continue;
                }

                AddAuditAddress(addresses, document.RootElement, nameof(AccountUser.Email));
                AddAuditAddress(addresses, document.RootElement, nameof(AccountUser.UserName));
            }
            catch (JsonException)
            {
            }
        }

        return addresses.ToList();
    }

    private static void AddAuditAddress(HashSet<string> addresses, JsonElement root, string propertyName)
    {
        if (!root.TryGetProperty(propertyName, out var value))
        {
            return;
        }

        if (value.ValueKind == JsonValueKind.String)
        {
            AddAddress(addresses, value.GetString());
            return;
        }

        if (value.ValueKind != JsonValueKind.Object)
        {
            return;
        }

        if (value.TryGetProperty("NewValue", out var newValue) && newValue.ValueKind == JsonValueKind.String)
        {
            AddAddress(addresses, newValue.GetString());
        }

        if (value.TryGetProperty("OldValue", out var oldValue) && oldValue.ValueKind == JsonValueKind.String)
        {
            AddAddress(addresses, oldValue.GetString());
        }
    }

    private static void AddAddress(HashSet<string> addresses, string? value)
    {
        if (!string.IsNullOrWhiteSpace(value))
        {
            addresses.Add(value);
        }
    }

    private async Task<List<Guid>> FindIdentityAuditLogIdsAsync(List<Guid> tenantUserIds, List<Guid> tenantRoleIds)
    {
        var patterns = tenantUserIds
            .Concat(tenantRoleIds)
            .Select(id => $"%{id}%")
            .Distinct()
            .ToArray();
        if (patterns.Length == 0)
        {
            return [];
        }

        return await _accountsDbContext.AuditLogs
            .FromSqlInterpolated($"""
                SELECT audit.*
                FROM "AuditLogs" AS audit
                WHERE audit."EntityId" = {Guid.Empty}
                  AND audit."Changes" IS NOT NULL
                  AND audit."EntityName" LIKE 'Identity%'
                  AND audit."Changes" ILIKE ANY ({patterns})
                """)
            .Select(audit => audit.Id)
            .ToListAsync();
    }

    private async Task<List<Guid>> CollectTenantEntityIdsAsync(
        Guid tenantId,
        List<Guid> tenantUserIds,
        List<Guid> tenantRoleIds,
        List<string> verificationAddresses)
    {
        var ids = new HashSet<Guid> { tenantId };
        ids.UnionWith(tenantUserIds);
        ids.UnionWith(tenantRoleIds);

        ids.UnionWith(await _accountsDbContext.Spaces.IgnoreQueryFilters()
            .Where(s => s.TenantId == tenantId).Select(s => s.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.SpaceUsers.IgnoreQueryFilters()
            .Where(s => s.TenantId == tenantId).Select(s => s.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.AppIntegrations.IgnoreQueryFilters()
            .Where(a => a.TenantId == tenantId).Select(a => a.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.TenantSubscriptions.IgnoreQueryFilters()
            .Where(s => s.TenantId == tenantId).Select(s => s.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.TenantCredits.IgnoreQueryFilters()
            .Where(c => c.TenantId == tenantId).Select(c => c.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.CreditUsages.IgnoreQueryFilters()
            .Where(c => c.TenantId == tenantId || (c.UsedByUserId.HasValue && tenantUserIds.Contains(c.UsedByUserId.Value)))
            .Select(c => c.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.ByokUsages.IgnoreQueryFilters()
            .Where(b => b.TenantId == tenantId || (b.UsedByUserId.HasValue && tenantUserIds.Contains(b.UsedByUserId.Value)))
            .Select(b => b.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.BillingDetails.IgnoreQueryFilters()
            .Where(b => b.TenantId == tenantId).Select(b => b.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.BillingHistories.IgnoreQueryFilters()
            .Where(b => b.TenantId == tenantId).Select(b => b.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.PaymentMethods.IgnoreQueryFilters()
            .Where(p => p.TenantId == tenantId).Select(p => p.Id).ToListAsync());
        ids.UnionWith(await _accountsDbContext.PaymentHistories.IgnoreQueryFilters()
            .Where(p => p.TenantId == tenantId).Select(p => p.Id).ToListAsync());

        if (tenantUserIds.Count > 0)
        {
            ids.UnionWith(await _accountsDbContext.ActiveSessions
                .Where(s => tenantUserIds.Contains(s.UserId)).Select(s => s.Id).ToListAsync());
            ids.UnionWith(await _accountsDbContext.SessionLogs
                .Where(s => tenantUserIds.Contains(s.UserId)).Select(s => s.Id).ToListAsync());
            ids.UnionWith(await _accountsDbContext.ObsoletePwds
                .Where(o => tenantUserIds.Contains(o.UserId)).Select(o => o.Id).ToListAsync());
        }

        if (tenantRoleIds.Count > 0)
        {
            ids.UnionWith(await _accountsDbContext.RolePermissions
                .Where(rp => tenantRoleIds.Contains(rp.AccountRoleId)).Select(rp => rp.Id).ToListAsync());
        }

        if (verificationAddresses.Count > 0)
        {
            ids.UnionWith(await _accountsDbContext.VerificationCodes
                .Where(v => verificationAddresses.Contains(v.Email)).Select(v => v.Id).ToListAsync());
        }

        return ids.ToList();
    }

    private async Task RepointReferencesToSurvivorAsync(List<Guid> tenantUserIds, Guid survivorId)
    {
        if (tenantUserIds.Count > 0)
        {
            await _accountsDbContext.Tenants
                .Where(t => tenantUserIds.Contains(t.CreatedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(t => t.CreatedByUserId, survivorId));
            await _accountsDbContext.Tenants
                .Where(t => tenantUserIds.Contains(t.LastModifiedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(t => t.LastModifiedByUserId, survivorId));

            await _accountsDbContext.Users
                .IgnoreQueryFilters()
                .Where(u => tenantUserIds.Contains(u.CreatedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(u => u.CreatedByUserId, survivorId));
            await _accountsDbContext.Users
                .IgnoreQueryFilters()
                .Where(u => tenantUserIds.Contains(u.LastModifiedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(u => u.LastModifiedByUserId, survivorId));

            await _accountsDbContext.Roles
                .IgnoreQueryFilters()
                .Where(r => r.CreatedByUserId.HasValue && tenantUserIds.Contains(r.CreatedByUserId.Value))
                .ExecuteUpdateAsync(s => s.SetProperty(r => r.CreatedByUserId, survivorId));
            await _accountsDbContext.Roles
                .IgnoreQueryFilters()
                .Where(r => r.LastModifiedByUserId.HasValue && tenantUserIds.Contains(r.LastModifiedByUserId.Value))
                .ExecuteUpdateAsync(s => s.SetProperty(r => r.LastModifiedByUserId, survivorId));

            await _accountsDbContext.PlatformVaultCredentials
                .Where(c => tenantUserIds.Contains(c.CreatedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(c => c.CreatedByUserId, survivorId));
            await _accountsDbContext.PlatformVaultCredentials
                .Where(c => tenantUserIds.Contains(c.LastModifiedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(c => c.LastModifiedByUserId, survivorId));

            await _accountsDbContext.RolePermissions
                .Where(rp => tenantUserIds.Contains(rp.CreatedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(rp => rp.CreatedByUserId, survivorId));
            await _accountsDbContext.RolePermissions
                .Where(rp => tenantUserIds.Contains(rp.LastModifiedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(rp => rp.LastModifiedByUserId, survivorId));

            await _accountsDbContext.BillingDetails
                .IgnoreQueryFilters()
                .Where(b => tenantUserIds.Contains(b.CreatedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(b => b.CreatedByUserId, survivorId));
            await _accountsDbContext.BillingDetails
                .IgnoreQueryFilters()
                .Where(b => tenantUserIds.Contains(b.LastModifiedByUserId))
                .ExecuteUpdateAsync(s => s.SetProperty(b => b.LastModifiedByUserId, survivorId));

            await RepointGlobalCreatedByReferencesAsync(tenantUserIds, survivorId);
        }
    }

    private async Task RepointGlobalCreatedByReferencesAsync(List<Guid> tenantUserIds, Guid survivorId)
    {
        await _accountsDbContext.AITasks
            .Where(a => tenantUserIds.Contains(a.CreatedByUserId))
            .ExecuteUpdateAsync(s => s.SetProperty(a => a.CreatedByUserId, survivorId));
        await _accountsDbContext.AITasks
            .Where(a => tenantUserIds.Contains(a.LastModifiedByUserId))
            .ExecuteUpdateAsync(s => s.SetProperty(a => a.LastModifiedByUserId, survivorId));

        await _accountsDbContext.CreditPlans
            .Where(c => tenantUserIds.Contains(c.CreatedByUserId))
            .ExecuteUpdateAsync(s => s.SetProperty(c => c.CreatedByUserId, survivorId));
        await _accountsDbContext.CreditPlans
            .Where(c => tenantUserIds.Contains(c.LastModifiedByUserId))
            .ExecuteUpdateAsync(s => s.SetProperty(c => c.LastModifiedByUserId, survivorId));

        await _accountsDbContext.Permissions
            .Where(p => tenantUserIds.Contains(p.CreatedByUserId))
            .ExecuteUpdateAsync(s => s.SetProperty(p => p.CreatedByUserId, survivorId));
        await _accountsDbContext.Permissions
            .Where(p => tenantUserIds.Contains(p.LastModifiedByUserId))
            .ExecuteUpdateAsync(s => s.SetProperty(p => p.LastModifiedByUserId, survivorId));

        await _accountsDbContext.SubscriptionPlans
            .Where(p => tenantUserIds.Contains(p.CreatedByUserId))
            .ExecuteUpdateAsync(s => s.SetProperty(p => p.CreatedByUserId, survivorId));
        await _accountsDbContext.SubscriptionPlans
            .Where(p => tenantUserIds.Contains(p.LastModifiedByUserId))
            .ExecuteUpdateAsync(s => s.SetProperty(p => p.LastModifiedByUserId, survivorId));
    }
}
