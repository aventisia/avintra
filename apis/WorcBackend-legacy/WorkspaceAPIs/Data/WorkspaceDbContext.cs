/* https://aspnano.com/build-multi-tenant-application-core-asp-net-7/
 * https://aspnano.com/asp-net-core-multi-tenant-app-multiple-databases-guide/
 * https://codewithmukesh.com/blog/multitenancy-in-aspnet-core/
*/

namespace WorkspaceAPIs.Data;

public class WorkspaceDbContext : DbContext
{
    private readonly ICurrentTenantService _currentTenantService;
    private Guid CurrentTenantId { get; set; }
    private Guid CurrentSpaceId { get; set; }

    public WorkspaceDbContext(
        ICurrentTenantService currentTenantService,
        DbContextOptions<WorkspaceDbContext> options) : base(options)
    {
        _currentTenantService = currentTenantService;
        CurrentTenantId = _currentTenantService.CurrentTenantId;
        CurrentSpaceId = _currentTenantService.CurrentSpaceId;
    }

    /// <summary>
    /// Moves the rest of the request, including the space query filters, to one space.
    /// </summary>
    public void UseSpace(Guid spaceId)
    {
        _currentTenantService.CurrentSpaceId = spaceId;
        CurrentSpaceId = spaceId;
    }

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        base.OnModelCreating(modelBuilder);

        // Global TenantId filters
        modelBuilder.Entity<Notification>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<NotificationUser>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<Ticket>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TicketComment>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TicketAttachment>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TicketHistory>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<Machine_FlowVersion>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<FlowVersionHistory>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<AgentRiskRegistry>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<QueueTransaction>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<QueueTransactionEvent>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TriggerFlowVersion>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<ResourceFlowAccess>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<OnPremModel>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TenantModelProvider>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TenantTelephonySetting>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TelephonyPhoneNumber>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TelephonyMenuOption>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<CodeAuditEntry>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<CodeAuditSettings>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TenantVoiceSettings>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<ConversationMessage>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<VectorStore>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<JobNodeExecutionLog>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);

        // Global SpaceId + TenantId filters.
        // Each entity is scoped by BOTH its owning tenant and its space:
        // - Tenant: only rows belonging to the current tenant.
        // - Space: Central (Guid.Empty) shows only rows in the Central space (SpaceId == null);
        //   a specific space shows only rows in that space.
        // These two conditions MUST be combined in a single HasQueryFilter call, because calling
        // HasQueryFilter twice on the same entity REPLACES the previous filter rather than ANDing it.
        modelBuilder.Entity<Flow>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<Folder>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<FlowVersion>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<Queue>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<ConfigStore>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<VaultCredential>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && qf.Scope == VaultCredentialScopeEnum.Space && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<KnowledgeBase>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<KnowledgeBaseFile>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<Skill>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<SkillFolder>().HasQueryFilter(qf => qf.IsGlobal || qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<SkillFile>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<SkillVersion>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<TenantSkill>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<Tool>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<TenantPlatformTool>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<User_Tool>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<ConnectorConnectAttempt>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        // Machines are a tenant-global pool (not scoped by space) — any machine in the tenant
        // can execute jobs/flow versions from any space.
        modelBuilder.Entity<Machine>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<Job>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<Conversation>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<UserChatProfile>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<UserChatProfile>().HasIndex(i => new { i.TenantId, i.UserId }).IsUnique();
        modelBuilder.Entity<ChatProject>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<ChatProject>().HasIndex(i => new { i.TenantId, i.UserId });
        modelBuilder.Entity<ChatProjectFile>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<ChatProjectFile>().HasIndex(i => new { i.TenantId, i.ProjectId });
        modelBuilder.Entity<ChatArtifact>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        modelBuilder.Entity<ChatAutomation>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));
        // API keys are tenant-global credentials (not scoped by space): authorization is
        // permission-based, and key-authenticated callers (RunnerApp, webhooks) send no space context.
        modelBuilder.Entity<ApiKey>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        modelBuilder.Entity<Trigger>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId && (CurrentSpaceId == Guid.Empty ? qf.SpaceId == null : qf.SpaceId == CurrentSpaceId));

        // TODO: Remove this temporary migration code after all legacy user mapping data
        // (FlowUser and QueueUser) has been successfully migrated
        // to ResourceUserAccess in all environments.
        // Apply global query filters to ensure users only see data elonging to the current tenant in a multi-tenant environment.
        if (CurrentTenantId != Guid.Empty)
        {
            modelBuilder.Entity<FlowUser>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
            modelBuilder.Entity<QueueUser>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
            modelBuilder.Entity<ResourceUserAccess>().HasQueryFilter(qf => qf.TenantId == CurrentTenantId);
        }

        // Unique property
        modelBuilder.Entity<WorkspaceUser>().HasIndex(index => index.UserName).IsUnique();
        modelBuilder.Entity<Flow>().HasIndex(index => new { index.TenantId, index.Name }).IsUnique();
        modelBuilder.Entity<Flow>().HasIndex(index => new { index.TenantId, index.CreatedByUserId, index.BuildKey }).IsUnique();
        modelBuilder.Entity<Machine>().HasIndex(index => new { index.Name }).IsUnique();
        modelBuilder.Entity<Ticket>().HasIndex(index => index.TicketNumber).IsUnique();
        modelBuilder.Entity<KnowledgeBase>().HasIndex(index => new { index.TenantId, index.SpaceId, index.EnvType, index.Name }).IsUnique();
        modelBuilder.Entity<KnowledgeBaseFile>().HasIndex(index => new { index.KnowledgeBaseId, index.FileName }).IsUnique();
        modelBuilder.Entity<ResourceUserAccess>().HasIndex(index => new { index.ResourceId, index.ResourceType, index.UserId }).IsUnique();
        modelBuilder.Entity<ApiKey>().HasIndex(index => index.KeyHash).IsUnique();
        modelBuilder.Entity<ApiKey>().Property(e => e.AllowedOrigins)
            .HasColumnType("jsonb")
            .HasDefaultValueSql("'[]'::jsonb")
            .HasConversion(
                v => System.Text.Json.JsonSerializer.Serialize(v, (JsonSerializerOptions?)null),
                v => System.Text.Json.JsonSerializer.Deserialize<List<string>>(v, (JsonSerializerOptions?)null) ?? new List<string>())
            .Metadata.SetValueComparer(
                new Microsoft.EntityFrameworkCore.ChangeTracking.ValueComparer<List<string>>(
                    (a, b) => (a ?? Enumerable.Empty<string>()).SequenceEqual(b ?? Enumerable.Empty<string>()),
                    c => (c ?? Enumerable.Empty<string>()).Aggregate(0, (acc, s) => HashCode.Combine(acc, s.GetHashCode())),
                    c => (c ?? new List<string>()).ToList()));
        modelBuilder.Entity<TenantTelephonySetting>().HasIndex(index => index.TenantId).IsUnique();
        modelBuilder.Entity<TelephonyPhoneNumber>().HasIndex(index => index.PhoneNumber).IsUnique();
        modelBuilder.Entity<TelephonyPhoneNumber>().HasIndex(index => new { index.TenantId, index.FlowId });
        modelBuilder.Entity<TelephonyMenuOption>().HasIndex(index => new { index.PhoneNumberId, index.Digits }).IsUnique();
        modelBuilder.Entity<TelephonyMenuOption>()
            .HasOne<TelephonyPhoneNumber>()
            .WithMany()
            .HasForeignKey(option => option.PhoneNumberId)
            .OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<ApiKey>().OwnsOne(e => e.Permissions, permissions =>
        {
            permissions.ToJson();
        });
        modelBuilder.Entity<ApiKey>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<ApiKey>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<Skill>().HasIndex(index => new { index.TenantId, index.SpaceId, index.EnvType, index.Name }).IsUnique();
        modelBuilder.Entity<SkillFile>().HasIndex(index => new { index.SkillId, index.FileName }).IsUnique();
        modelBuilder.Entity<SkillVersion>().HasIndex(index => new { index.SkillId, index.VersionNumber }).IsUnique();
        modelBuilder.Entity<SkillVersion>().HasIndex(index => index.SkillId).IsUnique().HasDatabaseName("IX_ai_SkillVersions_SkillId_Current").HasFilter("\"IsCurrent\" = true");
        modelBuilder.Entity<TenantSkill>().HasIndex(index => new { index.TenantId, index.SkillId }).IsUnique();
        modelBuilder.Entity<Tool>().HasIndex(index => new { index.TenantId, index.SpaceId, index.EnvType, index.Name }).IsUnique();
        modelBuilder.Entity<PlatformTool>().HasIndex(index => index.Name).IsUnique();
        modelBuilder.Entity<TenantPlatformTool>().HasIndex(index => new { index.TenantId, index.PlatformToolId }).IsUnique();
        modelBuilder.Entity<Queue>().HasIndex(index => new { index.TenantId, index.SpaceId, index.EnvType, index.Name }).IsUnique();
        modelBuilder.Entity<ConfigStore>().HasIndex(index => new { index.TenantId, index.SpaceId, index.EnvType, index.Name }).IsUnique();
        modelBuilder.Entity<VaultCredential>().HasIndex(index => new { index.TenantId, index.SpaceId, index.EnvType, index.Name }).IsUnique().HasFilter("\"Scope\" = 'Space'");
        modelBuilder.Entity<VaultCredential>().HasIndex(index => new { index.TenantId, index.Name }).IsUnique().HasDatabaseName("IX_vault_Credentials_TenantId_Name_TenantScope").HasFilter("\"Scope\" = 'Tenant'");
        // IMPORTANT NOTE: The User-scope name index (lower("Name")) and the tenant OAuth app
        // uniqueness index are created by raw SQL in AddUserConnectorConstraints and
        // HardenPersonalConnectors. EF Core 8 cannot model the expression index, so both are
        // intentionally absent here; future migrations must not recreate them.
        modelBuilder.Entity<User_Tool>().ToTable("ai_UserTools", table =>
            table.HasCheckConstraint(
                "CK_ai_UserTools_PlatformToolId_ToolId",
                "(\"PlatformToolId\" IS NOT NULL) <> (\"ToolId\" IS NOT NULL)"));
        modelBuilder.Entity<User_Tool>().HasIndex(index => new { index.UserId, index.PlatformToolId }).IsUnique().HasFilter("\"PlatformToolId\" IS NOT NULL");
        modelBuilder.Entity<User_Tool>().HasIndex(index => new { index.UserId, index.ToolId }).IsUnique().HasFilter("\"ToolId\" IS NOT NULL");
        modelBuilder.Entity<ConnectorConnectAttempt>().HasIndex(index => index.UserToolId).IsUnique();
        modelBuilder.Entity<ConnectorConnectAttempt>().Property(e => e.PendingCleanupCredentialIds)
            .HasColumnType("jsonb")
            .HasDefaultValueSql("'[]'::jsonb")
            .HasConversion(
                v => System.Text.Json.JsonSerializer.Serialize(v, (JsonSerializerOptions?)null),
                v => System.Text.Json.JsonSerializer.Deserialize<List<Guid>>(v, (JsonSerializerOptions?)null) ?? new List<Guid>())
            .Metadata.SetValueComparer(
                new Microsoft.EntityFrameworkCore.ChangeTracking.ValueComparer<List<Guid>>(
                    (a, b) => (a ?? Enumerable.Empty<Guid>()).SequenceEqual(b ?? Enumerable.Empty<Guid>()),
                    c => (c ?? Enumerable.Empty<Guid>()).Aggregate(0, (acc, id) => HashCode.Combine(acc, id.GetHashCode())),
                    c => (c ?? new List<Guid>()).ToList()));
        modelBuilder.Entity<Trigger>().HasIndex(index => new { index.TenantId, index.SpaceId, index.EnvType, index.Name }).IsUnique();
        modelBuilder.Entity<QueueTransaction>().HasIndex(e => new { e.SourceWorkItemId, e.RetryCount }).IsUnique();
        modelBuilder.Entity<Job>().HasIndex(e => new { e.SourceJobId, e.RetryCount }).IsUnique();
        modelBuilder.Entity<ResourceFlowAccess>().HasIndex(e => new { e.TenantId, e.ResourceType, e.ResourceId, e.FlowId }).IsUnique();
        
        // Enum to string conversion
        modelBuilder.Entity<Notification>().Property(e => e.Type).HasConversion(new EnumToStringConverter<NotificationTypesEnum>());
        modelBuilder.Entity<Notification>().Property(e => e.SourceType).HasConversion(new EnumToStringConverter<NotificationSourceEnum>());
        modelBuilder.Entity<Notification>().Property(e => e.DeliveryChannel).HasConversion(new EnumToStringConverter<DeliveryChannelEnum>());
        modelBuilder.Entity<Notification>().Property(e => e.AudienceScope).HasConversion(new EnumToStringConverter<AudienceScopeEnum>());
        modelBuilder.Entity<Notification>().Property(e => e.Status).HasConversion(new EnumToStringConverter<NotificationStatusEnum>());
        modelBuilder.Entity<Notification>().Property(e => e.RecurrenceFrequency).HasConversion(new EnumToStringConverter<NotificationRecurrenceEnum>());
        modelBuilder.Entity<Flow>().Property(e => e.Type).HasConversion(new EnumToStringConverter<FlowTypesEnum>());
        modelBuilder.Entity<ProjectTemplate>().Property(e => e.Type).HasConversion(new EnumToStringConverter<ProjectTemplateTypesEnum>());
        modelBuilder.Entity<ProjectTemplate>().Property(e => e.Status).HasConversion(new EnumToStringConverter<ProjectTemplateStatusesEnum>());
        modelBuilder.Entity<ProjectTemplate>().Property(e => e.AccessType).HasConversion(new EnumToStringConverter<TemplateAccessTypesEnum>());
        modelBuilder.Entity<Machine>().Property(e => e.OperatingSystem).HasConversion(new EnumToStringConverter<OsTypesEnum>());
        modelBuilder.Entity<Queue>().Property(e => e.Type).HasConversion(new EnumToStringConverter<QueueTypesEnum>());
        modelBuilder.Entity<Queue>().Property(e => e.ProcessingMode).HasConversion(new EnumToStringConverter<QueueProcessingModeEnum>());
        modelBuilder.Entity<QueueTransactionEvent>().Property(e => e.EventType).HasConversion(new EnumToStringConverter<QueueTransactionEventEnum>());
        modelBuilder.Entity<QueueUser>().Property(e => e.AccessType).HasConversion(new EnumToStringConverter<QueueWorkItemAccessTypesEnum>());
        modelBuilder.Entity<ConfigStore>().Property(e => e.Type).HasConversion(new EnumToStringConverter<ConfigStoreTypesEnum>());
        modelBuilder.Entity<ConfigStore>().Property(e => e.AccessLevel).HasConversion(new EnumToStringConverter<AccessLevelTypesEnum>());
        modelBuilder.Entity<ConfigStore>().Property(e => e.EnvType).HasConversion(new EnumToStringConverter<ConfigureEnvironmentType>()).HasDefaultValue(ConfigureEnvironmentType.Dev);
        modelBuilder.Entity<Trigger>().Property(e => e.TriggerType).HasConversion(new EnumToStringConverter<TriggerTypesEnum>());
        modelBuilder.Entity<Trigger>().Property(e => e.EnvType).HasConversion(new EnumToStringConverter<ConfigureEnvironmentType>()).HasDefaultValue(ConfigureEnvironmentType.Dev);
        modelBuilder.Entity<Queue>().Property(e => e.EnvType).HasConversion(new EnumToStringConverter<ConfigureEnvironmentType>()).HasDefaultValue(ConfigureEnvironmentType.Dev);
        modelBuilder.Entity<VaultCredential>().Property(e => e.Scope).HasConversion(new EnumToStringConverter<VaultCredentialScopeEnum>()).HasDefaultValue(VaultCredentialScopeEnum.Space);
        modelBuilder.Entity<VaultCredential>().Property(e => e.EnvType).HasConversion(new EnumToStringConverter<ConfigureEnvironmentType>()).HasDefaultValue(ConfigureEnvironmentType.Dev);
        modelBuilder.Entity<FlowUser>().Property(e => e.Type).HasConversion(new EnumToStringConverter<ProjectUserAccessEnum>());
        modelBuilder.Entity<VaultCredential>().Property(e => e.Type).HasConversion(new EnumToStringConverter<VaultCredentialTypesEnum>());
        modelBuilder.Entity<Job>().Property(e => e.Status).HasConversion(new EnumToStringConverter<JobStatusEnum>());
        modelBuilder.Entity<Job>().Property(e => e.Priority).HasConversion(new EnumToStringConverter<JobPriorityEnum>());
        modelBuilder.Entity<Job>().Property(e => e.TriggerType).HasConversion(new EnumToStringConverter<TriggerTypesEnum>());
        modelBuilder.Entity<OnPremModel>().Property(e => e.ProviderType).HasConversion(new EnumToStringConverter<OnPremModelProviderEnum>());
        modelBuilder.Entity<OnPremModel>().Property(e => e.Status).HasConversion(new EnumToStringConverter<OnPremModelStatusEnum>());
        modelBuilder.Entity<TenantModelProvider>().Property(e => e.ProviderType).HasConversion(new EnumToStringConverter<LLMProviderTypesEnum>());
        modelBuilder.Entity<CodeAuditSettings>().HasIndex(index => index.TenantId).IsUnique();
        modelBuilder.Entity<CodeAuditSettings>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<CodeAuditSettings>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<CodeAuditEntry>().HasIndex(index => new { index.TenantId, index.Timestamp });
        modelBuilder.Entity<CodeAuditEntry>().HasIndex(index => new { index.TenantId, index.UserId, index.Timestamp });
        modelBuilder.Entity<CodeAuditEntry>().HasIndex(index => new { index.TenantId, index.ConversationId });
        modelBuilder.Entity<CodeAuditEntry>().HasIndex(index => new { index.TenantId, index.ClientEntryId }).IsUnique();
        modelBuilder.Entity<CodeAuditEntry>().Property(e => e.Files)
            .HasColumnType("jsonb")
            .HasDefaultValueSql("'[]'::jsonb")
            .HasConversion(
                v => System.Text.Json.JsonSerializer.Serialize(v, (JsonSerializerOptions?)null),
                v => System.Text.Json.JsonSerializer.Deserialize<List<string>>(v, (JsonSerializerOptions?)null) ?? new List<string>())
            .Metadata.SetValueComparer(
                new Microsoft.EntityFrameworkCore.ChangeTracking.ValueComparer<List<string>>(
                    (a, b) => (a ?? Enumerable.Empty<string>()).SequenceEqual(b ?? Enumerable.Empty<string>()),
                    c => (c ?? Enumerable.Empty<string>()).Aggregate(0, (acc, s) => HashCode.Combine(acc, s.GetHashCode())),
                    c => (c ?? new List<string>()).ToList()));
        modelBuilder.Entity<TenantVoiceSettings>().Property(e => e.DictationProviderType).HasConversion(new EnumToStringConverter<LLMProviderTypesEnum>());
        modelBuilder.Entity<TenantVoiceSettings>().Property(e => e.ReadAloudProviderType).HasConversion(new EnumToStringConverter<LLMProviderTypesEnum>());
        modelBuilder.Entity<TenantVoiceSettings>().HasIndex(index => index.TenantId).IsUnique();
        modelBuilder.Entity<TenantVoiceSettings>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<TenantVoiceSettings>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<CodeAuditEntry>().Property(e => e.InputNames)
            .HasColumnType("jsonb")
            .HasDefaultValueSql("'[]'::jsonb")
            .HasConversion(
                v => System.Text.Json.JsonSerializer.Serialize(v, (JsonSerializerOptions?)null),
                v => System.Text.Json.JsonSerializer.Deserialize<List<string>>(v, (JsonSerializerOptions?)null) ?? new List<string>())
            .Metadata.SetValueComparer(
                new Microsoft.EntityFrameworkCore.ChangeTracking.ValueComparer<List<string>>(
                    (a, b) => (a ?? Enumerable.Empty<string>()).SequenceEqual(b ?? Enumerable.Empty<string>()),
                    c => (c ?? Enumerable.Empty<string>()).Aggregate(0, (acc, s) => HashCode.Combine(acc, s.GetHashCode())),
                    c => (c ?? new List<string>()).ToList()));
        modelBuilder.Entity<TenantModelProvider>().Property(e => e.EnabledModelIds)
            .HasColumnType("jsonb")
            .HasConversion(
                v => System.Text.Json.JsonSerializer.Serialize(v, (JsonSerializerOptions?)null),
                v => System.Text.Json.JsonSerializer.Deserialize<List<string>>(v, (JsonSerializerOptions?)null) ?? new List<string>())
            .Metadata.SetValueComparer(
                new Microsoft.EntityFrameworkCore.ChangeTracking.ValueComparer<List<string>>(
                    (a, b) => (a ?? Enumerable.Empty<string>()).SequenceEqual(b ?? Enumerable.Empty<string>()),
                    c => (c ?? Enumerable.Empty<string>()).Aggregate(0, (acc, s) => HashCode.Combine(acc, s.GetHashCode())),
                    c => (c ?? new List<string>()).ToList()));
        modelBuilder.Entity<TenantModelProvider>().Property(e => e.EnabledModels)
            .HasColumnType("jsonb")
            .HasDefaultValueSql("'[]'::jsonb")
            .HasConversion(
                v => System.Text.Json.JsonSerializer.Serialize(v, (JsonSerializerOptions?)null),
                v => System.Text.Json.JsonSerializer.Deserialize<List<EnabledModel>>(v, (JsonSerializerOptions?)null) ?? new List<EnabledModel>())
            .Metadata.SetValueComparer(
                new Microsoft.EntityFrameworkCore.ChangeTracking.ValueComparer<List<EnabledModel>>(
                    (a, b) => (a ?? Enumerable.Empty<EnabledModel>()).Select(m => new { m.ModelId, m.Capability }).SequenceEqual((b ?? Enumerable.Empty<EnabledModel>()).Select(m => new { m.ModelId, m.Capability })),
                    c => (c ?? Enumerable.Empty<EnabledModel>()).Aggregate(0, (acc, m) => HashCode.Combine(acc, m.ModelId, m.Capability)),
                    c => (c ?? new List<EnabledModel>()).Select(m => new EnabledModel { ModelId = m.ModelId, Capability = m.Capability }).ToList()));
        modelBuilder.Entity<Conversation>().Property(e => e.Status).HasConversion(new EnumToStringConverter<ConversationStatusEnum>());
        modelBuilder.Entity<Conversation>().Property(e => e.Channel).HasConversion(new EnumToStringConverter<ConversationChannelEnum>());
        modelBuilder.Entity<Conversation>().Property(e => e.VoiceSource)
            .HasConversion(new EnumToStringConverter<ConversationVoiceSourceEnum>())
            .HasDefaultValue(ConversationVoiceSourceEnum.Studio);
        modelBuilder.Entity<ConversationMessage>().Property(e => e.Role).HasConversion(new EnumToStringConverter<ConversationMessageSenderEnum>());
        modelBuilder.Entity<KnowledgeBase>().Property(e => e.VectorStore).HasConversion(new EnumToStringConverter<VectorStoreEnum>());
        modelBuilder.Entity<KnowledgeBase>().Property(e => e.EnvType).HasConversion(new EnumToStringConverter<ConfigureEnvironmentType>()).HasDefaultValue(ConfigureEnvironmentType.Dev);
        modelBuilder.Entity<KnowledgeBaseFile>().Property(e => e.Status).HasConversion(new EnumToStringConverter<VectorizationStatusEnum>());
        modelBuilder.Entity<ResourceUserAccess>().Property(e => e.AccessLevel).HasConversion(new EnumToStringConverter<ResourceAccessTypeEnum>());
        modelBuilder.Entity<ResourceUserAccess>().Property(e => e.ResourceType).HasConversion(new EnumToStringConverter<ResourceTypeEnum>());
        modelBuilder.Entity<ResourceFlowAccess>().Property(e => e.ResourceType).HasConversion(new EnumToStringConverter<ResourceTypeEnum>());
        modelBuilder.Entity<Skill>().Property(e => e.Type).HasConversion(new EnumToStringConverter<ComponentTypeEnum>());
        modelBuilder.Entity<Skill>().Property(e => e.EnvType).HasConversion(new EnumToStringConverter<ConfigureEnvironmentType>()).HasDefaultValue(ConfigureEnvironmentType.Dev);
        modelBuilder.Entity<Tool>().Property(e => e.Type).HasConversion(new EnumToStringConverter<ComponentTypeEnum>());
        modelBuilder.Entity<Tool>().Property(e => e.AuthenticationType).HasConversion(new EnumToStringConverter<ToolAuthenticationTypeEnum>());
        modelBuilder.Entity<Tool>().Property(e => e.EnvType).HasConversion(new EnumToStringConverter<ConfigureEnvironmentType>()).HasDefaultValue(ConfigureEnvironmentType.Dev);

        // Ticket enum to string conversion
        modelBuilder.Entity<Ticket>().Property(e => e.RequestType).HasConversion(new EnumToStringConverter<RequestTypeEnum>());
        modelBuilder.Entity<Ticket>().Property(e => e.Status).HasConversion(new EnumToStringConverter<TicketStatusEnum>());
        modelBuilder.Entity<Ticket>().Property(e => e.Complexity).HasConversion(new EnumToStringConverter<ComplexityEnum>());
        modelBuilder.Entity<Ticket>().Property(e => e.RiskLevel).HasConversion(new EnumToStringConverter<RiskLevelEnum>());

        // AgentRiskRegistry enum-to-string conversions
        modelBuilder.Entity<AgentRiskRegistry>().Property(e => e.CompositeTier).HasConversion(new EnumToStringConverter<AgentRiskTierEnum>());
        modelBuilder.Entity<AgentRiskRegistry>().Property(e => e.Status).HasConversion(new EnumToStringConverter<AgentRiskLifecycleStatusEnum>());
        modelBuilder.Entity<AgentRiskRegistry>().HasIndex(index => new { index.FlowVersionId }).IsUnique();

        // Configure Many-to-Many relationship between User and Notification
        modelBuilder.Entity<WorkspaceUser>().HasMany(many => many.NotificationUsers).WithOne(one => one.User).HasForeignKey(fKey => fKey.UserId).IsRequired();
        modelBuilder.Entity<Notification>().HasMany(many => many.NotificationUsers).WithOne(one => one.Notification).HasForeignKey(fKey => fKey.NotificationId).IsRequired();

        // Configure Many-to-Many relationship between Machine and flow
        modelBuilder.Entity<Machine_FlowVersion>().HasKey(mf => new { mf.MachineId, mf.FlowVersionId });
        modelBuilder.Entity<Machine>().HasMany(many => many.MachineFlowVersions).WithOne(one => one.Machine).HasForeignKey(fKey => fKey.MachineId).IsRequired().OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<FlowVersion>().HasMany(many => many.FlowVersionMachines).WithOne(one => one.FlowVersion).HasForeignKey(fKey => fKey.FlowVersionId).IsRequired();

        // Configure One-to-Many relationship between User and Machine
        modelBuilder.Entity<Machine>().HasOne(one => one.User).WithMany(many => many.Machines).HasForeignKey(fKey => fKey.UserId).OnDelete(DeleteBehavior.Restrict);

        // Configure One-to-Many relationship
        modelBuilder.Entity<Flow>().HasMany(f => f.FlowVersions).WithOne(one => one.Flow).HasForeignKey(fKey => fKey.FlowId).IsRequired();
        modelBuilder.Entity<Queue>().HasMany(many => many.QueueTransactions).WithOne(one => one.Queue).HasForeignKey(fKey => fKey.QueueId).IsRequired().OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<FlowVersion>().HasMany(many => many.Jobs).WithOne(one => one.FlowVersion).HasForeignKey(fKey => fKey.FlowVersionId).IsRequired();
        modelBuilder.Entity<EncryptedKeyValue>().HasOne(one => one.VaultCredential).WithMany(many => many.EncryptedKeyValues).HasForeignKey(fKey => fKey.VaultCredentialId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<QueueTransactionEvent>().HasOne(one => one.QueueTransaction).WithMany(many => many.QueueTransactionEvents).HasForeignKey(fKey => fKey.QueueTransactionId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<QueueUser>().HasOne(one => one.Queue).WithMany(many => many.QueueUsers).HasForeignKey(fKey => fKey.QueueId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<FlowVersion>().HasOne(one => one.Flow).WithMany(many => many.FlowVersions).HasForeignKey(fKey => fKey.FlowId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<FlowUser>().HasOne(one => one.Flow).WithMany(many => many.FlowUsers).HasForeignKey(fKey => fKey.FlowId).OnDelete(DeleteBehavior.Cascade);

        modelBuilder.Entity<ChatArtifact>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<ChatArtifact>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<ChatArtifact>().HasOne(one => one.PreviousVersion).WithMany().HasForeignKey(f => f.PreviousVersionId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<ChatAutomation>().HasOne(one => one.Conversation).WithMany().HasForeignKey(f => f.ConversationId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<ChatAutomation>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<ChatAutomation>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<TemplateResource>().HasOne(one => one.ProjectTemplate).WithMany(many => many.TemplateResources).HasForeignKey(fKey => fKey.ProjectTemplateId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<TicketComment>().HasOne(one => one.Ticket).WithMany(many => many.Comments).HasForeignKey(fKey => fKey.TicketId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<TicketComment>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<TicketComment>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<TicketAttachment>().HasOne(one => one.Ticket).WithMany(many => many.Attachments).HasForeignKey(fKey => fKey.TicketId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<TicketHistory>().HasOne(one => one.Ticket).WithMany(many => many.History).HasForeignKey(fKey => fKey.TicketId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<NotificationUser>().HasOne(one => one.Notification).WithMany(many => many.NotificationUsers).HasForeignKey(fKey => fKey.NotificationId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<KnowledgeBaseFile>().HasOne(one => one.KnowledgeBase).WithMany(many => many.Files).HasForeignKey(fKey => fKey.KnowledgeBaseId).IsRequired().OnDelete(DeleteBehavior.Cascade);

        modelBuilder.Entity<SkillFile>()
            .HasOne(one => one.Skill)
            .WithMany(many => many.Files)
            .HasForeignKey(fKey => fKey.SkillId)
            .IsRequired()
            .OnDelete(DeleteBehavior.Cascade);

        // Configure One-to-One relationship between Tool and WorkspaceUser
        modelBuilder.Entity<Tool>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<Tool>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);

        modelBuilder.Entity<TenantPlatformTool>().HasOne(one => one.PlatformTool).WithMany().HasForeignKey(f => f.PlatformToolId).OnDelete(DeleteBehavior.Cascade);

        modelBuilder.Entity<User_Tool>().HasOne(one => one.User).WithMany().HasForeignKey(f => f.UserId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<User_Tool>().HasOne(one => one.PlatformTool).WithMany().HasForeignKey(f => f.PlatformToolId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<User_Tool>().HasOne(one => one.Tool).WithMany().HasForeignKey(f => f.ToolId).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<User_Tool>().HasOne(one => one.Credential).WithMany().HasForeignKey(f => f.CredentialId).OnDelete(DeleteBehavior.SetNull);
        modelBuilder.Entity<User_Tool>().HasOne(one => one.SourceTenantCredential).WithMany().HasForeignKey(f => f.SourceTenantCredentialId).OnDelete(DeleteBehavior.SetNull);
        modelBuilder.Entity<User_Tool>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<ConnectorConnectAttempt>().HasOne(one => one.UserTool).WithMany().HasForeignKey(f => f.UserToolId).OnDelete(DeleteBehavior.Cascade);

        modelBuilder.Entity<SkillVersion>()
            .HasOne(one => one.Skill)
            .WithMany()
            .HasForeignKey(fKey => fKey.SkillId)
            .IsRequired()
            .OnDelete(DeleteBehavior.Cascade);

        modelBuilder.Entity<TenantSkill>().HasOne(one => one.Skill).WithMany().HasForeignKey(f => f.SkillId).OnDelete(DeleteBehavior.Cascade);

        modelBuilder.Entity<ResourceFlowAccess>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);

        // Configure One-to-One relationship between Notification and WorkspaceUser
        modelBuilder.Entity<Notification>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<Notification>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);

        // Configure One-to-One relationship between Flow and WorkspaceUser
        modelBuilder.Entity<Flow>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<Flow>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<Folder>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<Folder>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<Flow>().HasOne<Folder>().WithMany().HasForeignKey(f => f.FolderId).OnDelete(DeleteBehavior.SetNull);
        modelBuilder.Entity<SkillFolder>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<SkillFolder>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<Skill>().HasOne<SkillFolder>().WithMany().HasForeignKey(s => s.FolderId).OnDelete(DeleteBehavior.SetNull);
        // IMPORTANT NOTE: The lower("Name") partial unique indexes on ai_SkillFolders (global and tenant scopes)
        // are created by raw SQL in AddSkillFolders. EF Core 8 cannot model expression indexes, so they are
        // intentionally absent here; future migrations must not recreate them.

        // Configure One-to-One relationship between Ticket and WorkspaceUser
        modelBuilder.Entity<Ticket>().HasOne(one => one.CreatedByUser).WithMany().HasForeignKey(f => f.CreatedByUserId).OnDelete(DeleteBehavior.Restrict);
        modelBuilder.Entity<Ticket>().HasOne(one => one.LastModifiedByUser).WithMany().HasForeignKey(f => f.LastModifiedByUserId).OnDelete(DeleteBehavior.Restrict);

        modelBuilder.Entity<FlowVersionHistory>().HasOne(one => one.FlowVersion).WithMany(many => many.FlowVersionHistories).HasForeignKey(fKey => fKey.FlowVersionId).OnDelete(DeleteBehavior.Cascade);

        modelBuilder.Entity<Conversation>().HasOne(one => one.FlowVersion).WithMany(many => many.Conversations).HasForeignKey(fKey => fKey.FlowVersionId).IsRequired(false).OnDelete(DeleteBehavior.Cascade);
        modelBuilder.Entity<Conversation>().HasOne(one => one.Project).WithMany().HasForeignKey(fKey => fKey.ProjectId).IsRequired(false).OnDelete(DeleteBehavior.SetNull);
        modelBuilder.Entity<ConversationMessage>().HasOne(one => one.Conversation).WithMany(many => many.Messages).HasForeignKey(fKey => fKey.ConversationId).IsRequired().OnDelete(DeleteBehavior.Cascade);

        // Configure One-to-Many relationship between Job and JobNodeExecutionLog
        modelBuilder.Entity<JobNodeExecutionLog>()
            .HasOne(one => one.Job)
            .WithMany(many => many.NodeExecutionLogs)
            .HasForeignKey(fKey => fKey.JobId)
            .OnDelete(DeleteBehavior.Cascade);

        // Indexes for ws_NodeExecutionLogs
        modelBuilder.Entity<JobNodeExecutionLog>()
            .HasIndex(index => new { index.TenantId, index.JobId, index.NodeId, index.NodeExecutionId, index.RetryAttempt });

        // Registers the pgvector extension in PostgreSQL.
        // CRITICAL: Must be enabled before migrations or any vector column usage, otherwise the application will fail at runtime.
        modelBuilder.HasPostgresExtension("vector");

        // Maps Embedding to a 1536-dimension PostgreSQL vector column.
        // CRITICAL: Dimension must exactly match the embedding model output, or inserts and similarity queries will fail.
        modelBuilder.Entity<VectorStore>()
                .Property(x => x.Embedding)
                .HasColumnType("vector(1536)");
    }
    // On Save Changes - write tenant Id to table
    public override int SaveChanges()
    {
        foreach (var entry in ChangeTracker.Entries<IMustHaveTenant>().ToList())
        {
            switch (entry.State)
            {
                case EntityState.Added:
                    // Only stamp the tenant when it has not already been set explicitly.
                    // The Super Admin notification flow pre-sets TenantId per target tenant
                    // so a single notification can be delivered across multiple tenants.
                    if (entry.Entity.TenantId == Guid.Empty)
                        entry.Entity.TenantId = CurrentTenantId;
                    break;
            }
        }

        // Auto-stamp SpaceId on newly added entities that have a SpaceId property.
        // When in a specific space (not Central), new records are assigned to that space.
        // Only stamp when the entity does not already have an explicit SpaceId set, so
        // flows that assign a SpaceId explicitly are not overridden.
        if (CurrentSpaceId != Guid.Empty)
        {
            foreach (var entry in ChangeTracker.Entries().ToList())
            {
                if (entry.State == EntityState.Added)
                {
                    // IMPORTANT NOTE: tenant-level and personal vault credentials must stay outside every space, so they are never stamped.
                    if (entry.Entity is VaultCredential { Scope: not VaultCredentialScopeEnum.Space })
                        continue;

                    // IMPORTANT NOTE: library skills are tenant-wide by convention, so they stay outside every space.
                    if (entry.Entity is Skill { Type: ComponentTypeEnum.Platform })
                        continue;

                    // IMPORTANT NOTE: a public voice channel has no request JWT, so a browser or
                    // webhook header must never move its conversation into a space.
                    if (entry.Entity is Conversation { VoiceSource: not ConversationVoiceSourceEnum.Studio })
                        continue;

                    var spaceIdProp = entry.Entity.GetType().GetProperty("SpaceId");
                    if (spaceIdProp != null && spaceIdProp.PropertyType == typeof(Guid?) &&
                        spaceIdProp.GetValue(entry.Entity) == null)
                    {
                        spaceIdProp.SetValue(entry.Entity, CurrentSpaceId);
                    }
                }
            }
        }

        var result = base.SaveChanges();

        return result;
    }

    // On Save Changes Async - write tenant Id to table
    public override async Task<int> SaveChangesAsync(CancellationToken cancellationToken = new CancellationToken())
    {
        foreach (var entry in ChangeTracker.Entries<IMustHaveTenant>().ToList())
        {
            switch (entry.State)
            {
                case EntityState.Added:
                    // Only stamp the tenant when it has not already been set explicitly.
                    // The Super Admin notification flow pre-sets TenantId per target tenant
                    // so a single notification can be delivered across multiple tenants.
                    if (entry.Entity.TenantId == Guid.Empty)
                        entry.Entity.TenantId = CurrentTenantId;
                    break;
            }
        }

        // Auto-stamp SpaceId on newly added entities that have a SpaceId property.
        // When in a specific space (not Central), new records are assigned to that space.
        // Only stamp when the entity does not already have an explicit SpaceId set, so
        // flows that assign a SpaceId explicitly are not overridden.
        if (CurrentSpaceId != Guid.Empty)
        {
            foreach (var entry in ChangeTracker.Entries().ToList())
            {
                if (entry.State == EntityState.Added)
                {
                    // IMPORTANT NOTE: tenant-level and personal vault credentials must stay outside every space, so they are never stamped.
                    if (entry.Entity is VaultCredential { Scope: not VaultCredentialScopeEnum.Space })
                        continue;

                    // IMPORTANT NOTE: library skills are tenant-wide by convention, so they stay outside every space.
                    if (entry.Entity is Skill { Type: ComponentTypeEnum.Platform })
                        continue;

                    // IMPORTANT NOTE: a public voice channel has no request JWT, so a browser or
                    // webhook header must never move its conversation into a space.
                    if (entry.Entity is Conversation { VoiceSource: not ConversationVoiceSourceEnum.Studio })
                        continue;

                    var spaceIdProp = entry.Entity.GetType().GetProperty("SpaceId");
                    if (spaceIdProp != null && spaceIdProp.PropertyType == typeof(Guid?) &&
                        spaceIdProp.GetValue(entry.Entity) == null)
                    {
                        spaceIdProp.SetValue(entry.Entity, CurrentSpaceId);
                    }
                }
            }
        }

        var result = await base.SaveChangesAsync(cancellationToken);
        return result;
    }

    public DbSet<WorkspaceUser> Users { get; set; }
    public DbSet<Conversation> Conversations { get; set; }
    public DbSet<ConversationMessage> ConversationMessages { get; set; }
    public DbSet<Notification> Notifications { get; set; }
    public DbSet<NotificationUser> NotificationUsers { get; set; }
    public DbSet<Flow> Flows { get; set; }
    public DbSet<Folder> Folders { get; set; }

    public DbSet<UserChatProfile> UserChatProfiles { get; set; }
    public DbSet<ChatAutomation> ChatAutomations { get; set; }
    public DbSet<ChatProject> ChatProjects { get; set; }
    public DbSet<ChatProjectFile> ChatProjectFiles { get; set; }
    public DbSet<Machine> Machines { get; set; }
    public DbSet<ProjectTemplate> ProjectTemplates { get; set; }
    public DbSet<TemplateResource> TemplateResources { get; set; }
    public DbSet<FlowVersion> FlowVersions { get; set; }
    public DbSet<FlowVersionHistory> FlowVersionHistories { get; set; }
    public DbSet<AgentRiskRegistry> AgentRiskRegistries { get; set; }
    public DbSet<Queue> Queues { get; set; }
    public DbSet<QueueTransaction> QueueTransactions { get; set; }
    public DbSet<QueueTransactionEvent> QueueTransactionEvents { get; set; }
    public DbSet<QueueUser> QueueUsers { get; set; }
    public DbSet<Job> Jobs { get; set; }
    public DbSet<JobNodeExecutionLog> JobNodeExecutionLogs { get; set; }
    public DbSet<ConfigStore> ConfigStores { get; set; }
    public DbSet<FlowUser> FlowUsers { get; set; }
    public DbSet<Trigger> Triggers { get; set; }
    public DbSet<TriggerFlowVersion> TriggerFlowVersions { get; set; }
    public DbSet<VaultCredential> VaultCredentials { get; set; }
    public DbSet<EncryptedKeyValue> EncryptedKeyValues { get; set; }
    public DbSet<OnPremModel> OnPremModels { get; set; }
    public DbSet<TenantModelProvider> TenantModelProviders { get; set; }
    public DbSet<TenantTelephonySetting> TenantTelephonySettings { get; set; }
    public DbSet<TelephonyPhoneNumber> TelephonyPhoneNumbers { get; set; }
    public DbSet<TelephonyMenuOption> TelephonyMenuOptions { get; set; }
    public DbSet<CodeAuditEntry> CodeAuditEntries { get; set; }
    public DbSet<CodeAuditSettings> CodeAuditSettings { get; set; }
    public DbSet<TenantVoiceSettings> TenantVoiceSettings { get; set; }
    public DbSet<VectorStore> VectorStores { get; set; }
    public DbSet<KnowledgeBase> KnowledgeBases { get; set; }
    public DbSet<KnowledgeBaseFile> KnowledgeBaseFiles { get; set; }
    public DbSet<ApiKey> ApiKeys { get; set; }
    public DbSet<ResourceUserAccess> ResourceUserAccesses { get; set; }
    public DbSet<ResourceFlowAccess> ResourceFlowAccesses { get; set; }
    public DbSet<Skill> Skills { get; set; }
    public DbSet<SkillFolder> SkillFolders { get; set; }
    public DbSet<SkillFile> SkillFiles { get; set; }
    public DbSet<SkillVersion> SkillVersions { get; set; }
    public DbSet<TenantSkill> TenantSkills { get; set; }
    public DbSet<Tool> Tools { get; set; }
    public DbSet<PlatformTool> PlatformTools { get; set; }
    public DbSet<TenantPlatformTool> TenantPlatformTools { get; set; }
    public DbSet<User_Tool> User_Tools { get; set; }
    public DbSet<ConnectorConnectAttempt> ConnectorConnectAttempts { get; set; }
    public DbSet<Ticket> Tickets { get; set; }
    public DbSet<TicketComment> TicketComments { get; set; }
    public DbSet<TicketAttachment> TicketAttachments { get; set; }
    public DbSet<TicketHistory> TicketHistories { get; set; }
}
