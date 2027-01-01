using NodeLibrary.Core;

namespace WorkspaceAPIs.Services;

public interface IAutomationCodeRunService
{
    /// <summary>
    /// Runs Python for one automation run in a fresh sandbox, with its inputs as a JSON object, and records it in the code audit.
    /// </summary>
    Task<CodeRunResult> RunAsync(Guid jobId, CallerContext caller, string code, string inputsJson, int timeoutSeconds);
}
