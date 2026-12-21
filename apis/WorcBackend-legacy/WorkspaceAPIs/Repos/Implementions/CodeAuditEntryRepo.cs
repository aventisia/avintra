namespace WorkspaceAPIs.Repos;

public class CodeAuditEntryRepo : RepositoryBase<CodeAuditEntry, WorkspaceDbContext>, ICodeAuditEntryRepo
{
    public CodeAuditEntryRepo(WorkspaceDbContext workspaceDbContext) : base(workspaceDbContext)
    {
    }
}
