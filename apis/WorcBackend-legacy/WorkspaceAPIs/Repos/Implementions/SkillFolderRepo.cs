namespace WorkspaceAPIs.Repos;

public class SkillFolderRepo : RepositoryBase<SkillFolder, WorkspaceDbContext>, ISkillFolderRepo
{
    public SkillFolderRepo(WorkspaceDbContext workspaceDbContext) : base(workspaceDbContext)
    {
    }
}
