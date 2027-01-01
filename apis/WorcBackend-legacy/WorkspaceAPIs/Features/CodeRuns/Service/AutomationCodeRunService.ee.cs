using System.Diagnostics;
using System.Net;
using System.Net.Http.Headers;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;
using NodeLibrary.Core;

namespace WorkspaceAPIs.Services;

public class AutomationCodeRunService : IAutomationCodeRunService
{
    private const string LlmPipelineClientName = "LLMPipeline";
    private const string TokenHeaderName = "X-Code-Run-Token";
    private const string TokenAudience = "automation-code-runs";
    private const string CouldNotRun = "The code sandbox could not run this code.";
    private const string Stopped = "The run is no longer running, so no code was run.";
    private const string ReplyLost = "The reply was lost; the code may have run.";
    private const int MaxCodeBytes = 200_000;
    private const int MaxInputsBytes = 1024 * 1024;

    // IMPORTANT NOTE: LLM Pipeline waits up to the run's time limit plus 60 s for the sandbox service.
    private static readonly TimeSpan RequestTimeout = TimeSpan.FromMinutes(4);
    private static readonly JsonSerializerOptions PipelineJson = new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };

    private readonly IServiceScopeFactory _scopeFactory;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly CodeAuditIngestConfig _ingestConfig;
    private readonly ILogger<AutomationCodeRunService> _logger;

    public AutomationCodeRunService(
        IServiceScopeFactory scopeFactory,
        IHttpClientFactory httpClientFactory,
        EnvironmentConfig environmentConfig,
        CodeAuditIngestConfig ingestConfig,
        ILogger<AutomationCodeRunService> logger)
    {
        _scopeFactory = scopeFactory;
        _httpClientFactory = httpClientFactory;
        _environmentConfig = environmentConfig;
        _ingestConfig = ingestConfig;
        _logger = logger;
    }

    public async Task<CodeRunResult> RunAsync(Guid jobId, CallerContext caller, string code, string inputsJson, int timeoutSeconds)
    {
        try
        {
            // IMPORTANT NOTE: steps of one run may ask for code at the same time, so each call needs its own DbContext.
            using var scope = _scopeFactory.CreateScope();
            scope.ServiceProvider.GetRequiredService<ICurrentTenantService>().CurrentTenantId = caller.TenantId;
            var unitOfWork = scope.ServiceProvider.GetRequiredService<IUnitOfWork>();
            var accessToken = caller.AccessToken?.Trim();

            if (caller.UserId is not { } userId || string.IsNullOrEmpty(accessToken)
                || !await unitOfWork.WorkspaceUserRepo.GetByConditionAsync(u => u.Id == userId && u.TenantId == caller.TenantId).AnyAsync())
                return new CodeRunResult("This run has no person to run code as, so no code was run.");

            var job = unitOfWork.JobRepo
                .GetByConditionAsync(j => j.Id == jobId && j.TenantId == caller.TenantId)
                .IgnoreQueryFilters();
            var automation = await job
                .Select(j => new { j.FlowVersion!.Flow!.Name, j.FlowVersion.Flow.Type })
                .SingleOrDefaultAsync();
            if (automation is null)
                return new CodeRunResult(Stopped);

            if (automation.Type != FlowTypesEnum.Agent)
                return new CodeRunResult("Only automations can run code.");

            if (Encoding.UTF8.GetByteCount(code) > MaxCodeBytes)
                return new CodeRunResult("The code is over the 200,000 byte limit, so it was not run.");

            if (Encoding.UTF8.GetByteCount(inputsJson) > MaxInputsBytes)
                return new CodeRunResult("The inputs are over the 1 MB limit, so the code was not run.");

            if (_ingestConfig.MaxEntriesPerWorkspace > 0
                && await unitOfWork.CodeAuditEntryRepo.GetByConditionAsync(e => e.TenantId == caller.TenantId && e.JobId != null).CountAsync() >= _ingestConfig.MaxEntriesPerWorkspace)
                return new CodeRunResult("The workspace's code audit storage is full, so no code was run.");

            using var client = _httpClientFactory.CreateClient(LlmPipelineClientName);
            client.Timeout = RequestTimeout;
            var waiting = Stopwatch.StartNew();
            var inputNames = CodeAuditHelpers.ReadInputNames(inputsJson);

            while (true)
            {
                // IMPORTANT NOTE: Stop only marks the job and the flow keeps running. The sandbox holds a queued run a few
                // seconds at a time so that this check repeats until the code starts.
                if (!await job.AnyAsync(j => j.Status == JobStatusEnum.Running))
                    return new CodeRunResult(Stopped, WaitedMs: (int)waiting.ElapsedMilliseconds);

                var waited = waiting.Elapsed;
                var reply = await SendAsync(client, accessToken, userId, caller.TenantId, code, inputsJson, timeoutSeconds, waited.TotalSeconds);
                if (reply is { Retry: true })
                    continue;

                var audit = reply is null
                    ? new InsertCodeAuditEntryDto { Error = ReplyLost }
                    : reply.AuditEntry;
                if (audit is not null)
                {
                    var entry = CodeAuditHelpers.ToEntry(audit, CodeAuditHelpers.NormalizeOutcome(audit.Outcome));
                    entry.TenantId = caller.TenantId;
                    entry.UserId = userId;
                    entry.JobId = jobId;
                    entry.AutomationName = automation.Name;
                    entry.InputNames = inputNames;
                    if (reply is null)
                        entry.CodeSha256 = CodeAuditHelpers.ResolveCodeSha256(code);
                    await RecordAsync(unitOfWork, entry);
                }

                return new CodeRunResult(
                    reply is null ? CouldNotRun : reply.Error,
                    reply?.Stdout ?? string.Empty,
                    reply?.Stderr ?? string.Empty,
                    reply?.ExitCode,
                    reply?.TimedOut ?? false,
                    reply?.OomKilled ?? false,
                    reply?.OutputLimitHit ?? false,
                    reply is { Error: not null, AuditEntry: null }
                        ? (int)waiting.ElapsedMilliseconds
                        : (int)waited.TotalMilliseconds + (reply?.WaitedMs ?? 0),
                    reply?.ResultJson,
                    reply?.ScriptError);
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Code run for job {JobId} failed.", jobId);
            return new CodeRunResult(CouldNotRun);
        }
    }

    /// <summary>
    /// Asks LLM Pipeline to run the code once. Null means the request may have reached it and no usable reply came back.
    /// </summary>
    private async Task<PipelineCodeRun?> SendAsync(
        HttpClient client, string accessToken, Guid userId, Guid tenantId, string code, string inputsJson, int timeoutSeconds, double waitedSeconds)
    {
        try
        {
            using var request = new HttpRequestMessage(HttpMethod.Post, "automation-code-runs")
            {
                Content = JsonContent.Create(new { code, inputs_json = inputsJson, timeout_s = timeoutSeconds, waited_s = waitedSeconds }),
            };
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
            request.Headers.Add(TokenHeaderName, CreateRunToken(userId, tenantId, code, inputsJson));

            using var response = await client.SendAsync(request);
            if (response.IsSuccessStatusCode)
                return await response.Content.ReadFromJsonAsync<PipelineCodeRun>(PipelineJson);

            _logger.LogWarning("LLM Pipeline answered a code run with status {Status}.", (int)response.StatusCode);
            if (response.StatusCode >= HttpStatusCode.InternalServerError)
                return null;

            return new PipelineCodeRun(response.StatusCode == HttpStatusCode.Forbidden
                ? "The code sandbox is not available on this server."
                : CouldNotRun);
        }
        catch (HttpRequestException ex) when (ex.HttpRequestError is HttpRequestError.ConnectionError or HttpRequestError.NameResolutionError)
        {
            _logger.LogError(ex, "LLM Pipeline could not be reached for a code run.");
            return new PipelineCodeRun(CouldNotRun);
        }
        catch (Exception ex) when (ex is HttpRequestException or OperationCanceledException or System.Text.Json.JsonException)
        {
            _logger.LogError(ex, "The reply to a code run was lost.");
            return null;
        }
    }

    private async Task RecordAsync(IUnitOfWork unitOfWork, CodeAuditEntry entry)
    {
        try
        {
            await unitOfWork.CodeAuditEntryRepo.InsertAsync(entry);
            if (await unitOfWork.SaveAsync())
                return;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Code audit entry could not be saved.");
        }

        // IMPORTANT NOTE: the code has already run, so the log is the only place left to keep its record.
        _logger.LogWarning("automation_code_audit_entry_lost: {Entry}", System.Text.Json.JsonSerializer.Serialize(entry));
    }

    private string CreateRunToken(Guid userId, Guid tenantId, string code, string inputsJson)
    {
        var issuer = $"https://{_environmentConfig.AppBaseUrl}";
        return new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
        {
            Issuer = issuer,
            Audience = $"{issuer}/{TokenAudience}",
            Expires = DateTime.UtcNow.AddSeconds(30),
            Claims = new Dictionary<string, object>
            {
                ["uid"] = userId.ToString(),
                ["tid"] = tenantId.ToString(),
                ["code_sha256"] = CodeAuditHelpers.ResolveCodeSha256(code),
                ["inputs_sha256"] = CodeAuditHelpers.ResolveCodeSha256(inputsJson),
            },
            SigningCredentials = new SigningCredentials(
                new SymmetricSecurityKey(Encoding.UTF8.GetBytes(_environmentConfig.JwtSecretKey)),
                SecurityAlgorithms.HmacSha512),
        });
    }

    private sealed record PipelineCodeRun(
        string? Error,
        string? Stdout = null,
        string? Stderr = null,
        int? ExitCode = null,
        bool TimedOut = false,
        bool OomKilled = false,
        bool OutputLimitHit = false,
        int WaitedMs = 0,
        InsertCodeAuditEntryDto? AuditEntry = null,
        bool Retry = false,
        string? ResultJson = null,
        string? ScriptError = null);
}
