namespace WorkspaceAPIs.Repos;

public class TenantVoiceSettingsRepo : RepositoryBase<TenantVoiceSettings, WorkspaceDbContext>, ITenantVoiceSettingsRepo
{
    public TenantVoiceSettingsRepo(WorkspaceDbContext workspaceDbContext) : base(workspaceDbContext)
    {
    }
}
