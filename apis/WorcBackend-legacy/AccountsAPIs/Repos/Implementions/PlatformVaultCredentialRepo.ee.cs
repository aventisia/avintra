namespace AccountsAPIs.Repos;

public class PlatformVaultCredentialRepo : RepositoryBase<PlatformVaultCredential, AccountsDbContext>, IPlatformVaultCredentialRepo
{
    public PlatformVaultCredentialRepo(AccountsDbContext accountsDbContext) : base(accountsDbContext)
    {
    }
}
