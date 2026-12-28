namespace WorkspaceAPIs.Services;

public class FlowValidationException : InvalidOperationException
{
    public FlowValidationException(string message) : base(message)
    {
    }
}
