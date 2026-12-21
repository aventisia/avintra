namespace WorkspaceAPIs.Repos;

public class CodeAuditSettingsRepo : RepositoryBase<CodeAuditSettings, WorkspaceDbContext>, ICodeAuditSettingsRepo
{
    public CodeAuditSettingsRepo(WorkspaceDbContext workspaceDbContext) : base(workspaceDbContext)
    {
    }
}
