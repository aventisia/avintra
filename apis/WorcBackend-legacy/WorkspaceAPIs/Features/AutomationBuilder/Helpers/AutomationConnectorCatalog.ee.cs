using WorkspaceAPIs.Features.Corsair;

namespace WorkspaceAPIs.Helpers;

/// <summary>A connector action as Studio's picker lists it.</summary>
public sealed record AutomationConnectorAction(
    string Name,
    string Label,
    string App,
    string Description,
    string? Img,
    IReadOnlyList<string> SupportedPlatforms);

/// <summary>Searches the connector actions of Studio's picker and reads their settings.</summary>
public sealed class AutomationConnectorCatalog
{
    private const string InHouseMapping = "CloudConnectorActionSelectorMappingFile.json";
    private const string CorsairMapping = "CorsairActionSelectorMappingFile.json";
    private const string CorsairPrefix = "Corsair/";

    private static readonly HashSet<string> IgnoredWords =
        new(StringComparer.OrdinalIgnoreCase) { "a", "an", "the", "to", "from", "in", "on", "of", "my", "via" };

    private static readonly string[][] Synonyms =
    [
        ["send", "post", "create"],
        ["read", "get", "list", "search", "fetch"],
        ["mail", "email", "message", "mails", "emails", "messages"],
    ];

    private readonly string _inHouseRoot;
    private readonly string _corsairRoot;
    private IReadOnlyDictionary<string, AutomationConnectorAction>? _loaded;

    public AutomationConnectorCatalog(IWebHostEnvironment env, CorsairConfigRepository corsairConfigs)
        : this(Path.Combine(env.ContentRootPath, "Features", "CloudConnectors", "ConfigFiles"),
            corsairConfigs.ResolveConfigRoot())
    {
    }

    public AutomationConnectorCatalog(string inHouseRoot, string corsairRoot)
    {
        _inHouseRoot = Path.GetFullPath(inHouseRoot);
        _corsairRoot = Path.GetFullPath(corsairRoot);
    }

    public IReadOnlyList<AutomationConnectorAction> Search(string? query, int limit = 20)
    {
        var words = (query ?? "")
            .Split(new[] { ' ', ',', '.', ':', '/', '-', '_' }, StringSplitOptions.RemoveEmptyEntries)
            .Where(word => !IgnoredWords.Contains(word))
            .Select(word => Synonyms.FirstOrDefault(group =>
                group.Contains(word, StringComparer.OrdinalIgnoreCase))?.Prepend(word).ToArray() ?? [word])
            .ToList();

        if (words.Count == 0)
            return [];

        return Actions().Values
            .Select(action => (action, score: Score(action, words)))
            .Where(match => match.score > 0)
            .OrderByDescending(match => match.score)
            .ThenBy(match => match.action.Label.Length)
            .ThenBy(match => match.action.Name, StringComparer.Ordinal)
            .Take(limit)
            .Select(match => match.action)
            .ToList();
    }

    public AutomationStepDefinition? Find(string? actionName)
    {
        // IMPORTANT NOTE: only names the picker lists become a file path.
        if (actionName is null || !Actions().TryGetValue(actionName, out var action))
            return null;

        var path = ConfigPath(action.Name);
        if (!File.Exists(path))
            return null;

        var config = JsonNode.Parse(File.ReadAllText(path).TrimStart('\uFEFF'))!.AsObject();
        var settings = new List<AutomationSetting>();
        var results = new List<string>();

        foreach (var field in config["fields"]!.AsArray().OfType<JsonObject>())
        {
            var name = field["name"]!.GetValue<string>();

            if (string.Equals(field["direction"]?.GetValue<string>(), "Output", StringComparison.OrdinalIgnoreCase))
            {
                results.Add(name);
                continue;
            }

            settings.Add(ToSetting(field, name));
        }

        return new AutomationStepDefinition(
            action.Name,
            "cloudConnectorNode",
            action.Name,
            action.Label,
            action.Description,
            settings,
            results,
            Img: action.Img,
            SupportedPlatforms: action.SupportedPlatforms);
    }

    private static AutomationSetting ToSetting(JsonObject field, string name)
    {
        var type = field["type"]?.GetValue<string>() ?? "text";
        var kind = type switch
        {
            "credentials-select" => AutomationSettingKind.Credential,
            "password" => AutomationSettingKind.Secret,
            not ("checkbox" or "switch" or "number" or "slider" or "select")
                when AutomationValueChecks.IsSecretName(name) => AutomationSettingKind.Secret,
            not ("checkbox" or "switch" or "number" or "slider" or "select")
                when AutomationValueChecks.IsSensitiveName(name) => AutomationSettingKind.StudioOnly,
            "text" or "rich-text" or "textarea" => AutomationSettingKind.Text,
            "number" or "slider" => AutomationSettingKind.Number,
            "checkbox" or "switch" => AutomationSettingKind.Switch,
            "select" => AutomationSettingKind.Choice,
            "tag-input" => AutomationSettingKind.Tags,
            "json-editor" or "array" => AutomationSettingKind.Json,
            _ => AutomationSettingKind.StudioOnly,
        };

        var options = field["selectOptions"] is JsonArray selectOptions
            ? selectOptions.OfType<JsonObject>().Select(option => option["value"]?.ToString() ?? "").ToList()
            : null;

        var shownWhen = field["renderIf"]?["conditions"] is JsonArray conditions
            ? conditions.OfType<JsonObject>()
                .Where(condition => condition["field"] != null && condition["equals"] != null)
                .Select(condition => (condition["field"]!.ToString(), condition["equals"]!.ToString()))
                .ToList()
            : null;
        var anyCondition = field["renderIf"]?["_operator"]?.ToString() != "AND";

        var required = field["required"]?.ToString() == "true"
            || kind == AutomationSettingKind.Credential
            || name.Contains("Mailbox", StringComparison.OrdinalIgnoreCase);

        return new AutomationSetting(
            name,
            kind,
            field["label"]?.ToString() ?? name,
            required,
            field["defaultValue"]?.DeepClone(),
            options is { Count: > 0 } ? options : null,
            shownWhen is { Count: > 0 } ? shownWhen : null,
            anyCondition);
    }

    private string ConfigPath(string actionName) =>
        actionName.StartsWith(CorsairPrefix, StringComparison.Ordinal)
            ? Path.Combine(_corsairRoot, actionName[CorsairPrefix.Length..] + ".json")
            : Path.Combine(_inHouseRoot, actionName + ".json");

    // IMPORTANT NOTE: a deployment swaps the Corsair configs in place, so a load that found a file missing is not kept.
    private IReadOnlyDictionary<string, AutomationConnectorAction> Actions()
    {
        if (_loaded != null)
            return _loaded;

        var actions = LoadActions(out var complete);
        if (complete)
            _loaded = actions;

        return actions;
    }

    private Dictionary<string, AutomationConnectorAction> LoadActions(out bool complete)
    {
        complete = true;
        var actions = new Dictionary<string, AutomationConnectorAction>(StringComparer.Ordinal);

        foreach (var path in new[]
        {
            Path.Combine(_inHouseRoot, InHouseMapping),
            Path.Combine(_corsairRoot, CorsairMapping),
        })
        {
            if (!File.Exists(path))
            {
                complete = false;
                continue;
            }

            using var stream = File.OpenRead(path);
            using var mapping = JsonDocument.Parse(stream);

            foreach (var group in Enabled(mapping.RootElement))
            foreach (var category in Enabled(group.GetProperty("actionCategories")))
            foreach (var entry in Enabled(category.GetProperty("actions")))
            {
                var name = Read(entry, "name");
                if (Read(entry, "type") != "cloudConnectorNode"
                    || name is null
                    || !name.EndsWith("Connector", StringComparison.Ordinal)
                    || !File.Exists(ConfigPath(name)))
                {
                    continue;
                }

                var platforms = entry.TryGetProperty("supportedPlatforms", out var supported)
                    && supported.ValueKind == JsonValueKind.Array
                        ? supported.EnumerateArray().Select(platform => platform.GetString()!).ToArray()
                        : ["cloud"];

                if (!platforms.Contains("cloud"))
                    continue;

                actions[name] = new AutomationConnectorAction(
                    name,
                    Read(entry, "label") ?? name,
                    Read(category, "label") ?? "",
                    Read(entry, "description") ?? "",
                    Read(entry, "img"),
                    platforms);
            }
        }

        return actions;
    }

    private static IEnumerable<JsonElement> Enabled(JsonElement list) =>
        list.EnumerateArray().Where(item =>
            !item.TryGetProperty("disabled", out var disabled) || disabled.ValueKind != JsonValueKind.True);

    private static string? Read(JsonElement element, string property) =>
        element.TryGetProperty(property, out var value) && value.ValueKind == JsonValueKind.String
            ? value.GetString()
            : null;

    private static int Score(AutomationConnectorAction action, List<string[]> words)
    {
        var total = 0;

        foreach (var alternatives in words)
        {
            var best = 0;

            for (var index = 0; index < alternatives.Length; index++)
            {
                var word = alternatives[index];
                var weight =
                    Has(action.App, word) ? 8
                    : Has(action.Label, word) ? 6
                    : Has(action.Name, word) ? 4
                    : Has(action.Description, word) ? 2
                    : 0;

                best = Math.Max(best, index == 0 ? weight * 2 : weight);
            }

            if (best == 0)
                return 0;

            total += best;
        }

        return total;
    }

    private static bool Has(string text, string word) => text.Contains(word, StringComparison.OrdinalIgnoreCase);
}
