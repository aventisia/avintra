namespace WorkspaceAPIs.Helpers;

/// <summary>How a step setting's value is checked and stored.</summary>
public enum AutomationSettingKind
{
    Text,
    Code,
    Number,
    Switch,
    Choice,
    Tags,
    Json,
    NameValues,
    Conditions,
    VariableList,
    Credential,
    Secret,
    Automation,
    StudioOnly,
}

/// <summary>One setting of a step that chat may place.</summary>
public sealed record AutomationSetting(
    string Name,
    AutomationSettingKind Kind,
    string Label,
    bool Required = false,
    JsonNode? Default = null,
    IReadOnlyList<string>? Options = null,
    IReadOnlyList<(string Field, string Value)>? ShownWhen = null,
    bool ShownWhenAny = false);

/// <summary>A step type: how it looks on the canvas, its settings and its result names.</summary>
public sealed record AutomationStepDefinition(
    string Type,
    string NodeType,
    string Name,
    string Label,
    string Description,
    IReadOnlyList<AutomationSetting> Settings,
    IReadOnlyList<string> Results,
    string? Icon = null,
    string? Img = null,
    IReadOnlyList<string>? SupportedPlatforms = null);

/// <summary>The steps, other than connector actions, that chat may use.</summary>
public static class AutomationStepCatalog
{
    public const string Router = "router";
    public const string Loop = "loop";
    public const string Break = "break";
    public const string Continue = "continue";
    public const string CallAgent = "callAgent";
    public const string TextAi = "textAi";
    public const string Python = "python";
    public const string ForEachLoop = "ForEachLoop";
    public const string ConditionalLoop = "ConditionalLoop";

    private static readonly string[] Cloud = ["cloud"];
    private static readonly string[] CloudAndWindows = ["cloud", "windows"];

    public static IReadOnlyList<AutomationStepDefinition> All { get; } =
    [
        new(Router, "conditionalNode", "ConditionalActivity", "Router",
            "Runs the first branch whose conditions hold, otherwise the default branch.",
            [], [], Icon: "ConditionalNodeIcon", Img: "/function.png", SupportedPlatforms: CloudAndWindows),

        new(Loop, "forLoopNode", "LoopActivity", "Loop",
            "Repeats its steps for every item of a list, or while conditions hold.",
            [
                Choice("LoopType", "Loop type", ConditionalLoop, ConditionalLoop, ForEachLoop),
                new("Conditions", AutomationSettingKind.Conditions, "Conditions", Required: true,
                    ShownWhen: [("LoopType", ConditionalLoop)]),
                new("ListVariableName", AutomationSettingKind.VariableList, "List", Required: true,
                    ShownWhen: [("LoopType", ForEachLoop)]),
            ],
            ["CurrentItem", "CurrentItemIndex"],
            Icon: "LoopNodeIcon", Img: "/function.png", SupportedPlatforms: CloudAndWindows),

        new(Break, "breakLoopNode", "BreakLoopNode", "Break Loop",
            "Leaves the surrounding loop, optionally only when conditions hold.",
            [new("Conditions", AutomationSettingKind.Conditions, "Conditions")], [],
            Img: "/assets/BreakLoop.svg", SupportedPlatforms: CloudAndWindows),

        new(Continue, "continueLoopNode", "ContinueLoopNode", "Continue Loop",
            "Skips to the next round of the surrounding loop, optionally only when conditions hold.",
            [new("Conditions", AutomationSettingKind.Conditions, "Conditions")], [],
            Img: "/assets/BreakLoop.svg", SupportedPlatforms: CloudAndWindows),

        new("wait", "activityNode", "WaitNode", "Wait",
            "Pauses for a number of seconds.",
            [new("Seconds", AutomationSettingKind.Number, "Seconds", Required: true)], [],
            Img: "/assets/Wait.svg", SupportedPlatforms: CloudAndWindows),

        new(CallAgent, "callAgentNode", "CallAgentNode", "Call agent",
            "Runs another automation. Automation is its id; Inputs fills its declared inputs.",
            [
                new("Automation", AutomationSettingKind.Automation, "Automation", Required: true),
                new("Inputs", AutomationSettingKind.NameValues, "Inputs"),
            ],
            [], Icon: "CallAgentIcon", SupportedPlatforms: CloudAndWindows),

        new(Python, "activityNode", "RunSandboxPythonNode", "Python",
            "Runs Python in the sandbox. Inputs are read as inputs[\"name\"]; assign result to return data. "
            + "Calculations belong here. No internet and no package installs.",
            [
                new("StepDescription", AutomationSettingKind.Text, "What this step does"),
                new("Inputs", AutomationSettingKind.NameValues, "Inputs", Default: new JsonArray()),
                new("Code_python", AutomationSettingKind.Code, "Code", Required: true),
                new("TimeoutSeconds", AutomationSettingKind.Number, "Timeout in seconds", Default: 60),
            ],
            ["Result", "PrintedText"], Img: "/assets/Scripting.svg", SupportedPlatforms: Cloud),

        new(TextAi, "aiNode", "CreateInferencingAIAgent", "Text AI",
            "Asks a language model. Prompt holds the instructions and the data to work on.",
            [
                new("Prompt", AutomationSettingKind.Text, "Prompt", Required: true),
                new("CredentialName", AutomationSettingKind.Credential, "Model credential", Required: true),
                Text("Provider", "Provider", "openai"),
                Text("Model", "Model", "gpt-4o-mini"),
                new("JsonOutput", AutomationSettingKind.Switch, "Answer as JSON", Default: true),
            ],
            ["Result"], Img: "/assets/InferencingModel.svg", SupportedPlatforms: CloudAndWindows),

        new("httpRequest", "activityNode", "InvokeWebServiceNode", "HTTP Request",
            "Calls a web address.",
            [
                new("EndpointUrl", AutomationSettingKind.Text, "URL", Required: true),
                Choice("HttpMethod", "Method", "GET", "GET", "POST", "PUT", "DELETE", "PATCH"),
                new("RequestBody", AutomationSettingKind.Text, "Request body"),
                Text("ContentType", "Content type", "application/json"),
                Text("AcceptHeader", "Accept", "application/json"),
                Choice("AuthenticationType", "Authentication", "None", "None", "Basic", "Bearer"),
                new("Username", AutomationSettingKind.Text, "Username", Required: true,
                    ShownWhen: [("AuthenticationType", "Basic")]),
                new("Password", AutomationSettingKind.Secret, "Password",
                    ShownWhen: [("AuthenticationType", "Basic")]),
                new("BearerToken", AutomationSettingKind.Secret, "Bearer token",
                    ShownWhen: [("AuthenticationType", "Bearer")]),
                new("Headers", AutomationSettingKind.Text, "Headers"),
                new("TimeoutSeconds", AutomationSettingKind.Number, "Timeout in seconds", Default: 60),
                // IMPORTANT NOTE: these two weaken transport security or lend out the server's identity,
                // so only a person may turn them on, in Studio.
                new("UseDefaultCredentials", AutomationSettingKind.StudioOnly, "Use default credentials",
                    Default: false),
                new("IgnoreSslErrors", AutomationSettingKind.StudioOnly, "Ignore SSL errors", Default: false),
            ],
            ["Result", "ResponseCode", "ResponseHeaders"],
            Img: "/assets/HTTP.svg", SupportedPlatforms: CloudAndWindows),
    ];

    public static AutomationStepDefinition? Find(string? type) =>
        All.FirstOrDefault(step => string.Equals(step.Type, type, StringComparison.OrdinalIgnoreCase));

    /// <summary>Finds the step type a canvas node was made from.</summary>
    public static AutomationStepDefinition? FindByNodeName(string? nodeName) =>
        All.FirstOrDefault(step => string.Equals(step.Name, nodeName, StringComparison.Ordinal));

    private static AutomationSetting Choice(string name, string label, string fallback, params string[] options) =>
        new(name, AutomationSettingKind.Choice, label, Default: fallback, Options: options);

    private static AutomationSetting Text(string name, string label, string fallback) =>
        new(name, AutomationSettingKind.Text, label, Default: fallback);
}
