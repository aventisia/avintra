namespace WorkspaceAPIs.Repos;

public class TelephonyMenuOptionRepo : RepositoryBase<TelephonyMenuOption, WorkspaceDbContext>, ITelephonyMenuOptionRepo
{
    public TelephonyMenuOptionRepo(WorkspaceDbContext dbContext) : base(dbContext)
    {
    }
}
