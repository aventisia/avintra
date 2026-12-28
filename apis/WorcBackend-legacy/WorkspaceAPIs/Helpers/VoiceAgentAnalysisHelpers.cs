using System.Text.Json.Nodes;
using WorkspaceAPIs.Features.VoiceSessions.DTOs;

namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Reads and validates a VoiceAgent's after-call analysis settings.
/// </summary>
public static class VoiceAgentAnalysisHelpers
{
    /// <summary>Input key holding the analysis switch.</summary>
    public const string EnabledKey = "__AnalysisEnabled__Voice";

    /// <summary>Input key holding the model that reads the transcript.</summary>
    public const string ModelKey = "__ModelConfig__Analysis";

    /// <summary>Input key holding the selected standard results.</summary>
    public const string ResultsKey = "__AnalysisResults__Voice";

    /// <summary>Input key holding the success criteria.</summary>
    public const string CriteriaKey = "__AnalysisCriteria__Voice";

    /// <summary>Input key holding the custom fields.</summary>
    public const string FieldsKey = "__AnalysisFields__Voice";

    /// <summary>The standard results an agent can select, in display order.</summary>
    public static readonly IReadOnlyList<string> StandardResults =
        ["summary", "intent", "resolution", "satisfaction", "follow_ups", "unanswered_questions"];

    private const int MaxItems = 10;
    private const int MaxStatementLength = 200;
    private const int MaxNameLength = 60;
    private const int MaxDescriptionLength = 300;
    private const int MinOptions = 2;
    private const int MaxOptions = 20;
    private const string ListType = "list";

    private static readonly HashSet<string> FieldTypes =
        new(StringComparer.Ordinal) { "text", "number", "boolean", ListType };

    /// <summary>
    /// Reads the effective analysis settings, dropping incomplete criteria and fields.
    /// </summary>
    public static VoiceAnalysisSettingsDto Read(JsonObject nodeConfig)
    {
        var model = nodeConfig[ModelKey] as JsonObject;
        var results = ReadResults(nodeConfig);
        var criteria = ReadCriteria(nodeConfig).Where(item => CriterionError(item) is null).Take(MaxItems).ToList();
        var fields = ReadFields(nodeConfig)
            .Where(item => FieldError(item) is null)
            .DistinctBy(item => item.Name, StringComparer.OrdinalIgnoreCase)
            .Take(MaxItems)
            .ToList();

        return new VoiceAnalysisSettingsDto
        {
            Enabled = IsEnabled(nodeConfig) && results.Count + criteria.Count + fields.Count > 0,
            Provider = ReadText(model, "provider"),
            Model = ReadText(model, "model"),
            CredentialName = CredentialReferenceUtil.Resolve(model),
            Results = results,
            Criteria = criteria,
            Fields = fields,
        };
    }

    /// <summary>
    /// Validates the analysis settings before a VoiceAgent is published.
    /// </summary>
    /// <returns>An error message when invalid; otherwise, null.</returns>
    public static string? Validate(
        JsonObject? nodeConfig,
        IEnumerable<(string Provider, string Model, string? Capability)> enabledModels)
    {
        if (nodeConfig is null || !IsEnabled(nodeConfig))
            return null;

        var model = nodeConfig[ModelKey] as JsonObject;
        if (ReadText(model, "provider").Length == 0 || ReadText(model, "model").Length == 0)
            return "Call analysis needs a model. Pick a provider and model, or turn call analysis off.";
        if (DisabledModelError(nodeConfig, enabledModels) is string modelError)
            return modelError;

        var criteria = ReadCriteria(nodeConfig);
        var fields = ReadFields(nodeConfig);
        if (ReadResults(nodeConfig).Count + criteria.Count + fields.Count == 0)
            return "Call analysis has nothing to report. Select a result, or add a success criterion or custom field.";
        if (criteria.Count > MaxItems || fields.Count > MaxItems)
            return $"Call analysis allows up to {MaxItems} success criteria and {MaxItems} custom fields.";
        if (criteria.Select(CriterionError).FirstOrDefault(error => error is not null) is string criterionError)
            return criterionError;
        if (fields.Select(FieldError).FirstOrDefault(error => error is not null) is string fieldError)
            return fieldError;

        return fields.DistinctBy(item => item.Name, StringComparer.OrdinalIgnoreCase).Count() < fields.Count
            ? "Every custom field of call analysis needs a different name."
            : null;
    }

    /// <summary>
    /// Reports a selected analysis model that the tenant has not enabled.
    /// </summary>
    /// <returns>An error message when the model is not enabled; otherwise, null.</returns>
    public static string? DisabledModelError(
        JsonObject nodeConfig,
        IEnumerable<(string Provider, string Model, string? Capability)> enabledModels)
    {
        var config = nodeConfig[ModelKey] as JsonObject;
        var provider = ReadText(config, "provider");
        var model = ReadText(config, "model");

        return !IsEnabled(nodeConfig) || provider.Length == 0 || model.Length == 0 ||
            VoiceAgentGraphHelpers.IsModelEnabled(provider, model, "Text", enabledModels.ToList())
                ? null
                : $"Call analysis model '{model}' is not enabled for this tenant.";
    }

    private static string? CriterionError(VoiceAnalysisCriterionDto criterion) =>
        criterion.Statement.Length is 0 or > MaxStatementLength
            ? $"Every success criterion of call analysis needs a statement of {MaxStatementLength} characters or fewer."
            : null;

    private static string? FieldError(VoiceAnalysisFieldDto field)
    {
        if (field.Name.Length is 0 or > MaxNameLength)
            return $"Every custom field of call analysis needs a name of {MaxNameLength} characters or fewer.";
        if (!FieldTypes.Contains(field.Type))
            return "Every custom field of call analysis needs a type: Text, Number, Yes/No, or One of a list.";
        if (field.Description.Length is 0 or > MaxDescriptionLength)
            return $"Every custom field of call analysis needs a description of {MaxDescriptionLength} characters or fewer.";
        if (field.Type == ListType &&
            (field.Options.Count is < MinOptions or > MaxOptions || field.Options.Any(option => option.Length > MaxNameLength)))
            return $"A custom field of type One of a list needs {MinOptions} to {MaxOptions} different options of {MaxNameLength} characters or fewer.";

        return null;
    }

    private static bool IsEnabled(JsonObject nodeConfig) =>
        nodeConfig[EnabledKey] is JsonValue value && value.TryGetValue<bool>(out var enabled) && enabled;

    private static List<string> ReadResults(JsonObject nodeConfig) =>
        nodeConfig[ResultsKey] is JsonArray selected
            ? StandardResults.Where(result => selected.Any(item => Text(item) == result)).ToList()
            : [.. StandardResults];

    private static List<VoiceAnalysisCriterionDto> ReadCriteria(JsonObject nodeConfig) =>
        (nodeConfig[CriteriaKey] as JsonArray ?? [])
            .Select(item => new VoiceAnalysisCriterionDto { Statement = ReadText(item, "statement") })
            .ToList();

    private static List<VoiceAnalysisFieldDto> ReadFields(JsonObject nodeConfig) =>
        (nodeConfig[FieldsKey] as JsonArray ?? [])
            .Select(item => new VoiceAnalysisFieldDto
            {
                Name = ReadText(item, "name"),
                Type = ReadText(item, "type"),
                Description = ReadText(item, "description"),
                Options = ((item as JsonObject)?["options"] as JsonArray ?? [])
                    .Select(Text)
                    .Where(option => option.Length > 0)
                    .Distinct(StringComparer.OrdinalIgnoreCase)
                    .ToList(),
            })
            .ToList();

    private static string ReadText(JsonNode? node, string key) => Text((node as JsonObject)?[key]);

    private static string Text(JsonNode? node) =>
        node is JsonValue value && value.TryGetValue<string>(out var text) ? text.Trim() : string.Empty;
}
