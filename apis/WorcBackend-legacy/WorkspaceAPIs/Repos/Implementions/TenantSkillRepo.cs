namespace WorkspaceAPIs.Repos;

public class TenantSkillRepo : RepositoryBase<TenantSkill, WorkspaceDbContext>, ITenantSkillRepo
{
    public TenantSkillRepo(WorkspaceDbContext workspaceDbContext) : base(workspaceDbContext)
    {
    }
}
