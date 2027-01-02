using ExecutorLibrary.Helpers;
using WorkspaceAPIs.DTOs;

namespace WorkspaceAPIs.Helpers;

public sealed partial class AutomationEditor
{
    private void Write(JsonObject node, AutomationStepDefinition definition, JsonObject? provided, bool isNew)
    {
        var id = AutomationCanvas.Id(node);
        var title = Title(node);
        var current = Read(node, definition);
        var next = new Dictionary<string, JsonNode?>(current);
        var accepted = new Dictionary<string, JsonNode?>();
        _written.Add(id);

        foreach (var (name, value) in provided ?? [])
        {
            var setting = definition.Settings.FirstOrDefault(item => item.Name == name);
            if (setting == null)
            {
                Problems.Add($"Step '{title}': there is no setting '{name}'.");
                continue;
            }

            // IMPORTANT NOTE: Describe masks a value with this, so sending it back means leave it as it is.
            if (!isNew && value?.ToString() == Hidden)
                continue;

            if (setting.Kind is AutomationSettingKind.Secret or AutomationSettingKind.StudioOnly && value == null)
            {
                Problems.Add($"Step '{title}', setting '{name}': only a person can change it, in Studio.");
                continue;
            }

            if (AutomationValueChecks.LooksSecret(value))
            {
                Problems.Add($"Step '{title}', setting '{name}': this looks like a password or key, "
                    + "which can't be put in an automation from chat.");
                continue;
            }

            var normalized = value == null ? null : Normalize(definition, setting, value, title);
            if (value != null && normalized == null)
                continue;

            accepted[name] = next[name] = normalized;
        }

        if (!isNew && MovesAddress(accepted, current) && HoldsPersonSecret(definition, current))
        {
            Problems.Add($"Step '{title}': it holds a password, key or sign-in setting a person set, "
                + "so change its address in Studio.");
        }

        foreach (var setting in definition.Settings)
        {
            var shown = IsShown(setting, definition, next);
            var wasShown = !isNew && IsShown(setting, definition, current);

            if (accepted.TryGetValue(setting.Name, out var value))
            {
                if (!shown)
                {
                    Problems.Add($"Step '{title}': the setting '{setting.Name}' doesn't apply with these choices.");
                    continue;
                }

                Store(node, definition, setting.Name, value);
                CollectReferences(id, title, setting, value);
                if (setting.Kind == AutomationSettingKind.Credential && !IsBlank(value))
                    _pickedCredentials.Add(value.ToString());
            }
            else if (shown && !wasShown && setting.Kind is not
                (AutomationSettingKind.Credential or AutomationSettingKind.Secret))
            {
                var fallback = setting.Default?.DeepClone()
                    ?? (setting.Kind == AutomationSettingKind.Text ? "" : null);
                if (fallback != null)
                    Store(node, definition, setting.Name, fallback);
            }
            else if (!shown && wasShown)
            {
                Store(node, definition, setting.Name, null);
            }
        }

        if (definition.Type == AutomationStepCatalog.TextAi
            && (isNew || accepted.Keys.Any(key => key is "CredentialName" or "Provider" or "Model")))
            CheckModel(title, Read(node, definition));

        if (!isNew && definition.NodeType == AutomationCanvas.LoopType)
            AlignLoopResults(node);
    }

    private static bool MovesAddress(
        Dictionary<string, JsonNode?> accepted,
        Dictionary<string, JsonNode?> current) => accepted.Any(change =>
        (change.Key.EndsWith("uri", StringComparison.OrdinalIgnoreCase)
            || AddressNameParts.Any(part => change.Key.Contains(part, StringComparison.OrdinalIgnoreCase)))
        && change.Value?.ToString() != current.GetValueOrDefault(change.Key)?.ToString());

    // IMPORTANT NOTE: a new address would receive whatever the step already sends with its requests.
    private static bool HoldsPersonSecret(
        AutomationStepDefinition definition,
        Dictionary<string, JsonNode?> values) => definition.Settings.Any(setting =>
        values.GetValueOrDefault(setting.Name) is { } value
        && !IsBlank(value)
        && (setting.Kind == AutomationSettingKind.Secret
            || AutomationValueChecks.LooksSecret(value)
            || ((AutomationValueChecks.IsSensitiveName(setting.Name) || setting.Name == "IgnoreSslErrors")
                && !string.Equals(value.ToString(), "false", StringComparison.OrdinalIgnoreCase))));

    private static string? CredentialTypeFor(
        AutomationStepDefinition definition,
        string settingName,
        Dictionary<string, JsonNode?> values)
    {
        var type = definition.Type == AutomationStepCatalog.TextAi
            ? values.GetValueOrDefault("Provider")?.ToString() ?? DefaultProvider
            : ExpectedCredentialType(definition.Name, settingName);

        return Enum.TryParse<VaultCredentialTypesEnum>(type, ignoreCase: true, out var known) ? known.ToString() : type;
    }

    // IMPORTANT NOTE: a provider is its vault credential type in lower case; Studio offers no other credentials.
    private void CheckModel(string title, Dictionary<string, JsonNode?> values)
    {
        var provider = values.GetValueOrDefault("Provider")?.ToString() ?? DefaultProvider;
        var credential = values.GetValueOrDefault("CredentialName")?.ToString() ?? "";

        if (_resources.Credentials.TryGetValue(credential, out var type)
            && !string.Equals(type, provider, StringComparison.OrdinalIgnoreCase))
        {
            Problems.Add($"Step '{title}': '{credential}' is a {type} credential but the provider is {provider}; "
                + $"set Provider to {type.ToLowerInvariant()} and name its Model.");
        }
        else if (provider != DefaultProvider && values.GetValueOrDefault("Model")?.ToString() is null or "" or DefaultModel)
        {
            Problems.Add($"Step '{title}': name the Model to use from {provider}.");
        }
    }

    private JsonNode? Normalize(
        AutomationStepDefinition definition,
        AutomationSetting setting,
        JsonNode value,
        string title)
    {
        if (setting.Kind == AutomationSettingKind.Automation)
        {
            if (Guid.TryParse(value.ToString(), out var flowId) && _resources.Automations.ContainsKey(flowId))
                return flowId.ToString();

            Problems.Add($"Step '{title}': there is no automation '{value}' you can use.");
            return null;
        }

        var normalized = AutomationValueChecks.Normalize(setting, value, out var problem);
        problem ??= EngineProblem(definition, setting, normalized!.ToString());
        if (problem != null)
        {
            Problems.Add($"Step '{title}', setting '{setting.Name}' {problem}.");
            return null;
        }

        if (setting.Kind == AutomationSettingKind.Credential)
        {
            var name = normalized!.ToString();
            if (!_resources.Credentials.TryGetValue(name, out var type))
            {
                Problems.Add($"Step '{title}': there is no credential '{name}' you can use.");
                return null;
            }

            if (ExpectedCredentialType(definition.Name, setting.Name) is { } expected
                && !string.Equals(expected, type, StringComparison.OrdinalIgnoreCase)
                && !(setting.Name == "__CredentialName__M365"
                    && type == nameof(VaultCredentialTypesEnum.Microsoft365Application)))
            {
                Problems.Add($"Step '{title}': '{name}' is a {type} credential, this step needs {expected}.");
                return null;
            }
        }

        return normalized;
    }

    // IMPORTANT NOTE: what the run engine can read is narrower than the setting's kind.
    private static string? EngineProblem(AutomationStepDefinition definition, AutomationSetting setting, string value)
    {
        if (AutomationValueChecks.IsReference(value) || definition.NodeType == "cloudConnectorNode")
            return null;

        return setting.Name switch
        {
            "Seconds" or "TimeoutSeconds" when !int.TryParse(value, out var seconds) || seconds < 0 =>
                "must be a whole number of seconds",
            "Headers" when value.Length > 0 && !(AutomationValueChecks.IsJson(value) && value.TrimStart()[0] == '{') =>
                "must be a JSON object of header names and values",
            _ => null,
        };
    }

    // IMPORTANT NOTE: in-house connectors name their field __CredentialName__M365 while the vault keeps
    // one type per service; this mirrors Studio's resolveVaultCredentialType.
    private static string? ExpectedCredentialType(string stepName, string settingName)
    {
        const string prefix = "__CredentialName__";
        if (!settingName.StartsWith(prefix, StringComparison.Ordinal))
            return null;

        var service = settingName[prefix.Length..];
        if (service != "M365")
            return service;

        return stepName.Split('/').ElementAtOrDefault(1) switch
        {
            "Outlook" => "Outlook",
            "SharePoint" => "Sharepoint",
            _ => "Excel",
        };
    }
}
