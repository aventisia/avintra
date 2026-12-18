namespace WorkspaceAPIs.Repos;

public class SkillVersionRepo : RepositoryBase<SkillVersion, WorkspaceDbContext>, ISkillVersionRepo
{
    public SkillVersionRepo(WorkspaceDbContext workspaceDbContext) : base(workspaceDbContext)
    {
    }
}
