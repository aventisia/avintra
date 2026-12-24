using System.Text.Json;
using WorkspaceAPIs.DTOs;
using WorkspaceAPIs.Enums;

namespace WorkspaceAPIs.Services;

/// <summary>
/// Defines the credential fields personal connectors accept and validates the
/// same payload before it is encrypted and mirrored to Corsair.
/// </summary>
public static class PersonalConnectorCredentialSchema
{
    private const string ApiKeyField = "ApiKey";
    private const string AccessTokenField = "AccessToken";
    private const string AccountSidField = "AccountSid";
    private const string AuthTokenField = "AuthToken";

    /// <summary>
    /// Gets the simple credential fields shown in the Home chat connect dialog.
    /// </summary>
    public static List<ConnectorCredentialFieldDto> GetFields(
        bool isCustom,
        ToolAuthenticationTypeEnum? authenticationType,
        VaultCredentialTypesEnum? credentialType)
    {
        if (isCustom)
        {
            return CustomFields(authenticationType);
        }

        if (credentialType is null)
        {
            return [];
        }

        return credentialType switch
        {
            VaultCredentialTypesEnum.GitHub =>
            [
                Field(AccessTokenField, "Personal access token", "password",
                    "A GitHub token with repository access."),
            ],
            VaultCredentialTypesEnum.Twilio =>
            [
                Field(AccountSidField, "Account SID", "text", "Your Twilio account SID."),
                Field(AuthTokenField, "Auth token", "password", "Your Twilio auth token."),
            ],
            _ =>
            [
                Field(ApiKeyField, "API key", "password", "Your provider API key."),
            ],
        };
    }

    /// <summary>
    /// Reads a flat <c>{ field: value }</c> payload against the canonical field list.
    /// </summary>
    public static bool TryParseFields(
        IReadOnlyList<ConnectorCredentialFieldDto> fields,
        object? data,
        out Dictionary<string, string> values,
        out string error)
    {
        values = new Dictionary<string, string>(StringComparer.Ordinal);
        error = string.Empty;

        if (data is null)
        {
            error = "Credential data is required.";
            return false;
        }

        JsonElement root;
        try
        {
            using var document = JsonDocument.Parse(System.Text.Json.JsonSerializer.Serialize(data));
            root = document.RootElement.Clone();
        }
        catch (System.Text.Json.JsonException)
        {
            error = "Credential data must be a JSON object.";
            return false;
        }

        if (root.ValueKind != JsonValueKind.Object)
        {
            error = "Credential data must be a JSON object.";
            return false;
        }

        var raw = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var property in root.EnumerateObject())
        {
            if (property.Value.ValueKind != JsonValueKind.String)
            {
                error = $"Credential field '{property.Name}' must be text.";
                return false;
            }

            raw[property.Name] = property.Value.GetString() ?? string.Empty;
        }

        var known = fields.ToDictionary(field => field.Name, StringComparer.OrdinalIgnoreCase);
        foreach (var name in raw.Keys)
        {
            if (!known.ContainsKey(name))
            {
                error = $"Unsupported credential field '{name}'.";
                return false;
            }
        }

        foreach (var field in fields)
        {
            raw.TryGetValue(field.Name, out var value);
            if (value is null && !string.IsNullOrEmpty(field.DefaultValue))
            {
                value = field.DefaultValue;
            }

            value = (value ?? string.Empty).Trim();
            if (field.Required && value.Length == 0)
            {
                error = $"{field.Label} is required.";
                return false;
            }

            if (value.Length > 0)
            {
                values[field.Name] = value;
            }
        }

        if (values.Count == 0)
        {
            error = "Credential data is required.";
            return false;
        }

        return true;
    }

    /// <summary>
    /// Builds the credential payload stored in Vault and sent to the Corsair mirror.
    /// </summary>
    public static object BuildCredentialData(
        bool isCustom,
        ToolAuthenticationTypeEnum? authenticationType,
        Dictionary<string, string> values)
    {
        if (!isCustom)
        {
            return values;
        }

        return new Dictionary<string, object?>
        {
            ["Type"] = authenticationType?.ToString(),
            ["Parameters"] = values,
        };
    }

    private static List<ConnectorCredentialFieldDto> CustomFields(ToolAuthenticationTypeEnum? authenticationType) =>
        authenticationType switch
        {
            ToolAuthenticationTypeEnum.None => [],
            ToolAuthenticationTypeEnum.Basic =>
            [
                Field("username", "Username", "text"),
                Field("password", "Password", "password"),
            ],
            ToolAuthenticationTypeEnum.ApiKeyQuery =>
            [
                Field("parameterName", "Parameter name", "text"),
                Field("apiKey", "API key", "password"),
            ],
            ToolAuthenticationTypeEnum.ApiKeyHeader =>
            [
                Field("headerName", "Header name", "text", defaultValue: "Authorization"),
                Field("apiKey", "API key", "password"),
            ],
            _ =>
            [
                Field("token", "Bearer token", "password"),
            ],
        };

    private static ConnectorCredentialFieldDto Field(
        string name,
        string label,
        string type,
        string? description = null,
        string? defaultValue = null) =>
        new()
        {
            Name = name,
            Label = label,
            Type = type,
            Required = true,
            Description = description,
            DefaultValue = defaultValue,
        };
}
