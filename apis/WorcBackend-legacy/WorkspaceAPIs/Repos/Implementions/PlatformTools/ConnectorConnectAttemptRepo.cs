namespace WorkspaceAPIs.Repos;

public class ConnectorConnectAttemptRepo : RepositoryBase<ConnectorConnectAttempt, WorkspaceDbContext>, IConnectorConnectAttemptRepo
{
    public ConnectorConnectAttemptRepo(WorkspaceDbContext workspaceDbContext) : base(workspaceDbContext)
    {
    }
}
