namespace WorkspaceAPIs.Repos;

public class TenantTelephonySettingRepo : RepositoryBase<TenantTelephonySetting, WorkspaceDbContext>, ITenantTelephonySettingRepo
{
    public TenantTelephonySettingRepo(WorkspaceDbContext dbContext) : base(dbContext)
    {
    }
}
