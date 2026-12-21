namespace WorkspaceAPIs.Repos;

public class User_ToolRepo : RepositoryBase<User_Tool, WorkspaceDbContext>, IUser_ToolRepo
{
    public User_ToolRepo(WorkspaceDbContext workspaceDbContext) : base(workspaceDbContext)
    {
    }
}
