namespace WorkspaceAPIs.Repos;

public class ChatAutomationRepo : RepositoryBase<ChatAutomation, WorkspaceDbContext>, IChatAutomationRepo
{
    public ChatAutomationRepo(WorkspaceDbContext workspaceDbContext) : base(workspaceDbContext)
    {

    }
}
