namespace NodeLibrary.SandboxScriptingNodes;

[DisplayName("Python"), Description("Runs a Python script in a secure cloud sandbox.")]
[NodeMetadata(icon: "/assets/Scripting.svg", supportedPlatforms: "cloud", doNotRenderIf: "community")]
public class RunSandboxPythonNode : BaseNode
{
    private const int DefaultTimeoutSeconds = 60;
    private const int MaxTimeoutSeconds = 120;
    private const int MaxPrintedLogLength = 10_000;
    private const int MaxErrorLogLength = 64 * 1024;
    private const int MaxPrintedBytes = 64 * 1024;

    // IMPORTANT NOTE: the default encoder writes quotes and non-English text as six bytes each, which would count against the 1 MB input limit.
    private static readonly JsonSerializerOptions InputsJsonOptions = new() { Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

    [DisplayName("Description")]
    [Description("What this step does, in plain words. It is shown on the step's card.")]
    public InArgument<string> StepDescription { get; set; } = new InArgument<string>();

    [DisplayName("Inputs")]
    [Description("Values the script reads as inputs[\"name\"]. A value from an earlier step keeps its type.")]
    [NodeFieldType(NodeFieldTypeEnum.NameValueList)]
    [ResolveItemValues]
    public InArgument<List<Dictionary<string, object?>>> Inputs { get; set; } = new InArgument<List<Dictionary<string, object?>>>();

    [DisplayName("Code")]
    [Description("Assign result to return data to later steps. There is no internet and no package installs; use HTTP Request or a connector step for web calls. Libraries: pandas, numpy, scipy, scikit-learn, statsmodels, matplotlib, seaborn, openpyxl, xlsxwriter, python-docx, python-pptx, pypdf, reportlab, Pillow, beautifulsoup4, lxml, defusedxml.")]
    [NodeFieldType(NodeFieldTypeEnum.CodeDialog)]
    [KeepTemplateText]
    public required InArgument<string> Code_python { get; set; }

    [DisplayName("Time limit (seconds)")]
    [Description("60 by default, 120 at most.")]
    [NodeFieldType(NodeFieldTypeEnum.Number)]
    [DefaultValue(DefaultTimeoutSeconds)]
    public InArgument<int> TimeoutSeconds { get; set; } = new InArgument<int>(DefaultTimeoutSeconds);

    [DisplayName("Result")]
    [Description("The value the script assigned to result.")]
    public OutArgument<JsonElement> Result { get; set; } = new OutArgument<JsonElement>();

    [DisplayName("Printed Text")]
    [Description("What the script printed, including warnings.")]
    public OutArgument<string> PrintedText { get; set; } = new OutArgument<string>();

    public override int LogLengthLimit(string outputName) => outputName switch
    {
        nameof(PrintedText) => MaxPrintedLogLength,
        nameof(StatusMessage) => MaxErrorLogLength,
        _ => base.LogLengthLimit(outputName),
    };

    protected override async Task ExecuteAsync(INodeContext context)
    {
        // IMPORTANT NOTE: an output left unset keeps its value from an earlier Loop pass.
        Result.Set(context, JsonSerializer.SerializeToElement(string.Empty));
        PrintedText.Set(context, string.Empty);

        var runCode = CallerContext.Get(context)?.GetCodeRunner();
        if (runCode is null)
        {
            Fail(context, "Python runs only in an automation running on Avintra servers, not on a Windows machine.");
            return;
        }

        var code = Code_python?.Get(context);
        if (string.IsNullOrWhiteSpace(code))
        {
            Fail(context, "This step has no code.");
            return;
        }

        if (!TrySerializeInputs(Inputs?.Get(context), out var inputsJson, out var inputError))
        {
            Fail(context, inputError);
            return;
        }

        var requestedSeconds = TimeoutSeconds?.Get(context) ?? 0;
        var timeoutSeconds = requestedSeconds > 0 ? Math.Min(requestedSeconds, MaxTimeoutSeconds) : DefaultTimeoutSeconds;

        var run = await runCode(code, inputsJson, timeoutSeconds);
        PrintedText.Set(context, run.Stdout + run.Stderr);

        var failure = DescribeFailure(run, timeoutSeconds);
        if (failure is not null)
        {
            Fail(context, failure);
            return;
        }

        if (run.ResultJson is null)
            return;

        try
        {
            using var document = JsonDocument.Parse(run.ResultJson);
            if (document.RootElement.ValueKind != JsonValueKind.Null)
                Result.Set(context, document.RootElement.Clone());
        }
        catch (JsonException)
        {
            Fail(context, "The Result could not be read. It may be nested too deeply.");
        }
    }

    private void Fail(INodeContext context, string message)
    {
        // IMPORTANT NOTE: the job's remark takes this text, and the database rejects a NUL there, which would lose the whole run's logs.
        StatusMessage.Set(context, message.Replace("\0", string.Empty));
        IsSuccess.Set(context, false);
    }

    private static string? DescribeFailure(CodeRunResult run, int timeoutSeconds)
    {
        if (run.Error is not null)
            return run.Error;
        if (run.ScriptError is not null)
            return run.ScriptError;
        if (run.TimedOut)
            return $"The script was stopped at its time limit of {timeoutSeconds} seconds.";
        if (run.OomKilled)
            return "The script ran out of memory and was stopped.";
        if (run.OutputLimitHit || System.Text.Encoding.UTF8.GetByteCount(run.Stdout) + System.Text.Encoding.UTF8.GetByteCount(run.Stderr) > MaxPrintedBytes)
            return "Printed text went over the 64 KB limit.";
        return run.ExitCode == 0 ? null : $"The script stopped with exit code {run.ExitCode?.ToString() ?? "unknown"}.";
    }

    private static bool TrySerializeInputs(List<Dictionary<string, object?>>? rows, out string inputsJson, out string error)
    {
        inputsJson = "{}";
        error = string.Empty;
        var inputs = new Dictionary<string, object?>(StringComparer.Ordinal);

        foreach (var row in rows ?? [])
        {
            var name = row.GetValueOrDefault("name")?.ToString();
            var value = row.GetValueOrDefault("value");

            if (string.IsNullOrEmpty(name))
            {
                if (value is null or "")
                    continue;

                error = "An input has a value but no name.";
                return false;
            }

            if (value is System.Security.SecureString)
            {
                error = $"Input \"{name}\" is a credential, which a script cannot receive.";
                return false;
            }

            if (!inputs.TryAdd(name, value))
            {
                error = $"Two inputs are named \"{name}\".";
                return false;
            }
        }

        try
        {
            inputsJson = JsonSerializer.Serialize(inputs, InputsJsonOptions);
            return true;
        }
        catch (Exception ex) when (ex is JsonException or NotSupportedException or ArgumentException)
        {
            error = "An input is not plain data, so it cannot reach the script.";
            return false;
        }
    }
}
