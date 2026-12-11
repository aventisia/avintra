namespace WorkspaceAPIs.Repos;

public class TelephonyPhoneNumberRepo : RepositoryBase<TelephonyPhoneNumber, WorkspaceDbContext>, ITelephonyPhoneNumberRepo
{
    public TelephonyPhoneNumberRepo(WorkspaceDbContext dbContext) : base(dbContext)
    {
    }
}
