using ExecutorLibrary.Helpers;
using WorkspaceAPIs.DTOs;

namespace WorkspaceAPIs.Helpers;

/// <summary>The three stored parts of an automation version.</summary>
public sealed record AutomationContent(string? ReactFlowObject, string? FlowVariablesObject, string? InputOutputObject);

/// <summary>An automation the user may call from a Call agent step.</summary>
public sealed record AutomationCallTarget(
    Guid FlowId,
    Guid VersionId,
    string Name,
    int VersionNumber,
    IReadOnlyList<string> Inputs,
    IReadOnlyList<string> RequiredInputs);

/// <summary>What the user may use: step types, credentials (name and type) and other automations.</summary>
public sealed record AutomationResources(
    Func<string, AutomationStepDefinition?> FindConnector,
    IReadOnlyDictionary<string, string> Credentials,
    IReadOnlyDictionary<Guid, AutomationCallTarget> Automations)
{
    public AutomationStepDefinition? Find(string type) =>
        AutomationStepCatalog.Find(type) ?? FindConnector(type);
}

/// <summary>
/// Applies a plan or a set of edits to one automation and checks the outcome. Nothing it produces may be
/// saved while <see cref="Problems"/> holds anything.
/// </summary>
public sealed partial class AutomationEditor
{
    private const int MaxSteps = 200;
    private const string Hidden = "(hidden)";
    private const string Unreadable =
        "This automation's steps are connected in a way chat can't read; change it in Studio.";
    private const string DefaultProvider = "openai";
    private const string DefaultModel = "gpt-4o-mini";
    private const string FlowVariablesId = "__flow__";
    private const string OutputsId = "__outputs__";
    private const string TextAiPrompt = "__Prompt__Inferencing";
    private const string TextAiModel = "__ModelConfig__Inferencing";

    private static readonly string[] AddressNameParts =
        ["url", "host", "server", "endpoint", "domain", "address", "webhook", "proxy", "redirect", "site"];

    private static readonly Dictionary<string, string> TextAiModelKeys = new()
    {
        ["CredentialName"] = "credential_name",
        ["Provider"] = "provider",
        ["Model"] = "model",
        ["JsonOutput"] = "is_json_output",
    };

    private static readonly AutomationStepDefinition ConditionalBranch = new(
        "branch", AutomationCanvas.BranchType, "ConditionalBranchActivity", "Branch", "",
        [new AutomationSetting("Conditions", AutomationSettingKind.Conditions, "Conditions", Required: true)], []);

    private readonly AutomationCanvas _canvas;
    private readonly JsonArray _variables;
    private readonly JsonArray _inputsOutputs;
    private readonly AutomationResources _resources;
    private readonly Dictionary<string, string> _newNames = new(StringComparer.OrdinalIgnoreCase);
    private readonly List<(string NodeId, string Setting, string Name)> _references = [];
    private readonly Dictionary<string, HashSet<string>> _usedBefore;
    private readonly HashSet<string> _written = [];
    private readonly HashSet<string> _pickedCredentials = [];
    private readonly HashSet<string> _moved = [];
    private readonly HashSet<string> _movedSteps = [];
    private readonly List<AutomationCanvas.Group> _groups;
    private int _added;
    private bool _restructured;

    public AutomationEditor(AutomationContent? content, AutomationResources resources)
    {
        _canvas = content == null ? AutomationCanvas.Empty() : AutomationCanvas.Parse(content.ReactFlowObject);
        if (!_canvas.Nodes.Any())
            _canvas = AutomationCanvas.Empty();
        _variables = ParseArray(content?.FlowVariablesObject);
        _inputsOutputs = ParseArray(content?.InputOutputObject);
        _resources = resources;
        _groups = _canvas.Groups();
        if (!_canvas.IsReadable())
        {
            Problems.Add(Unreadable);
            _usedBefore = [];
            return;
        }

        _usedBefore = UsedAndAvailable(Scope().Visible);
    }

    public List<string> Problems { get; } = [];

    /// <summary>The steps an edit moved without rewriting them.</summary>
    public IReadOnlySet<string> Moved => _moved;

    /// <summary>The credential names this change put in a step.</summary>
    public IReadOnlySet<string> PickedCredentials => _pickedCredentials;

    public AutomationContent Content => new(
        _canvas.ToJson(),
        _variables.ToJsonString(),
        _inputsOutputs.ToJsonString());

    public void Build(AutomationPlanDto plan)
    {
        if (Problems.Count > 0 || HasEmptyEntry(System.Text.Json.JsonSerializer.SerializeToNode(plan)))
            return;

        CheckNoSecret("The name or description", plan.Name, plan.Description);
        AddInputs(plan.Inputs);
        _restructured = true;
        AppendSteps(plan.Steps, _canvas.RootId);
        Finish();
    }

    public void Apply(AutomationEditDto edit)
    {
        if (Problems.Count > 0 || HasEmptyEntry(System.Text.Json.JsonSerializer.SerializeToNode(edit)))
            return;

        AddInputs(edit.Inputs);

        foreach (var operation in edit.Operations)
        {
            switch (operation.Op.ToLowerInvariant())
            {
                case "add":
                    Add(operation);
                    break;
                case "change":
                    Change(operation);
                    break;
                case "move":
                    Move(operation);
                    break;
                case "remove":
                    Remove(operation);
                    break;
                case "addbranch":
                    AddBranch(operation);
                    break;
                case "removebranch":
                    RemoveBranch(operation);
                    break;
                default:
                    Problems.Add($"'{operation.Op}' is not an edit; use add, change, move, remove, "
                        + "addBranch or removeBranch.");
                    break;
            }

            if (Problems.Count > 0)
                return;
        }

        Finish();
    }

    /// <summary>The choices a person still has to make, in the steps this change wrote or in every step.</summary>
    public List<AutomationSetupItemDto> StillToSetUp(bool everyStep = false)
    {
        var items = new List<AutomationSetupItemDto>();

        foreach (var node in _canvas.Nodes.Where(node => everyStep || _written.Contains(AutomationCanvas.Id(node))))
        {
            if (DefinitionOf(node) is not { } definition)
                continue;

            var values = Read(node, definition);
            items.AddRange(definition.Settings
                .Where(setting => IsShown(setting, definition, values)
                    && (setting.Required || setting.Kind == AutomationSettingKind.Secret)
                    && IsBlank(values.GetValueOrDefault(setting.Name)))
                .Select(setting => setting.Kind == AutomationSettingKind.Credential
                    ? new AutomationSetupItemDto(
                        AutomationCanvas.Id(node),
                        Title(node),
                        setting.Label,
                        setting.Name,
                        CredentialTypeFor(definition, setting.Name, values))
                    : new AutomationSetupItemDto(AutomationCanvas.Id(node), Title(node), setting.Label)));

            if (definition.Type == AutomationStepCatalog.CallAgent && CalledBy(node) is { } called)
            {
                items.AddRange(called.RequiredInputs
                    .Where(name => IsBlank(InputValue(AutomationCanvas.Data(node), name)))
                    .Select(name => new AutomationSetupItemDto(AutomationCanvas.Id(node), Title(node), name)));
            }
        }

        return items;
    }

    private bool HasEmptyEntry(JsonNode? request)
    {
        if (!ContainsNullEntry(request))
            return false;

        Problems.Add("A list of steps, branches, inputs or changes has an empty entry.");
        return true;

        static bool ContainsNullEntry(JsonNode? node) => node switch
        {
            JsonObject o => o.Any(property => property.Key != "Settings" && ContainsNullEntry(property.Value)),
            JsonArray a => a.Any(item => item == null || ContainsNullEntry(item)),
            _ => false,
        };
    }
}
