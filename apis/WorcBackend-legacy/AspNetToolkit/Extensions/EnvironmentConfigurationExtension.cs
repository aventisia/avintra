namespace AspNetToolkit.Extensions;

public static class EnvironmentConfigurationExtension
{
    // Maximum length accepted for branding text values (app/company name).
    private const int BrandingNameMaxLength = 100;

    // IMPORTANT NOTE: the web apps mirror this color grammar in `isSafeBrandColor`
    // (`packages/ui/src/utils/branding-color-util.ts`); change both sides together.
    private const string BrandingColorChannel = @"(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])";
    private const string BrandingColorAlpha = @"(?:[01](?:\.[0-9]+)?|\.[0-9]+)";

    private static readonly Regex BrandingHexColorRegex = new(
        @"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$",
        RegexOptions.Compiled);

    private static readonly Regex BrandingRgbColorRegex = new(
        $@"^rgb\(\s*{BrandingColorChannel}\s*,\s*{BrandingColorChannel}\s*,\s*{BrandingColorChannel}\s*\)$",
        RegexOptions.Compiled);

    private static readonly Regex BrandingRgbaColorRegex = new(
        $@"^rgba\(\s*{BrandingColorChannel}\s*,\s*{BrandingColorChannel}\s*,\s*{BrandingColorChannel}\s*,\s*{BrandingColorAlpha}\s*\)$",
        RegexOptions.Compiled);

    /// <summary>
    /// Loads .env.local into process environment before Kestrel binds ports.
    /// </summary>
    public static void LoadDotEnvForKestrel()
    {
        var environment = Environment.GetEnvironmentVariable("ASPNETCORE_ENVIRONMENT")
            ?? Environment.GetEnvironmentVariable("DOTNET_ENVIRONMENT");
        if (environment != "Localhost")
            return;
        LoadDotEnvLocal();
    }

    /// <summary>
    /// Loads sensitive configuration from environment variables and merges with existing configuration
    /// </summary>
    public static IConfigurationRoot LoadEnvironmentConfiguration(
        this IConfigurationRoot config,
        bool isLocalhostEnvironment
    )
    {
        if (isLocalhostEnvironment)
        {
            LoadDotEnvLocal();
        }

        // Basic environment variables
        var APP_BASE_URL = GetRequiredEnvVar("APP_BASE_URL");

        // On-prem tenant credentials identify a paid deployment; a deployment with neither runs as
        // Community. The admin email is always required so the default platform user can be seeded.
        var ON_PREM_TENANT_ID = Environment.GetEnvironmentVariable("ON_PREM_TENANT_ID") ?? string.Empty;
        var ON_PREM_INSTANCE_KEY = Environment.GetEnvironmentVariable("ON_PREM_INSTANCE_KEY") ?? string.Empty;
        var ON_PREM_ADMIN_EMAIL = GetRequiredEnvVar("ON_PREM_ADMIN_EMAIL");

        // Community deployments never synchronize with GlobalAdmin. This rule mirrors
        // EnvironmentConfig.IsCommunityDeployment so the decision is made once here.
        var isCommunityDeployment = ResolveIsCommunityDeployment(ON_PREM_TENANT_ID, ON_PREM_INSTANCE_KEY);

        // Database and storage environment variables
        var POSTGRESQL_HOST = GetRequiredEnvVar("POSTGRESQL_HOST");
        var POSTGRESQL_PORT = Environment.GetEnvironmentVariable("POSTGRESQL_PORT") ?? config["EnvironmentConfig:PostgresqlPort"] ?? "5432";
        var POSTGRESQL_USERNAME = GetRequiredEnvVar("POSTGRESQL_USERNAME");
        var POSTGRESQL_PASSWORD = GetRequiredEnvVar("POSTGRESQL_PASSWORD");
        var POSTGRESQL_ACCOUNTS_DB_NAME = Environment.GetEnvironmentVariable("POSTGRESQL_ACCOUNTS_DB_NAME") ?? "AccountsDb";
        var POSTGRESQL_WORKSPACE_DB_NAME = Environment.GetEnvironmentVariable("POSTGRESQL_WORKSPACE_DB_NAME") ?? "WorkspaceDb";
        var AZURE_BLOB_STORAGE_CONNECTION_STRING = GetRequiredEnvVar("AZURE_BLOB_STORAGE_CONNECTION_STRING");

        // JWT environment variables
        var JWT_SECRET_KEY = GetRequiredEnvVar("JWT_SECRET_KEY");
        var JWT_VALIDITY_IN_MINUTES = Environment.GetEnvironmentVariable("JWT_VALIDITY_IN_MINUTES") ?? config["EnvironmentConfig:JwtValidityInMinutes"] ?? "60";
        var JWT_REFRESH_TOKEN_VALIDITY_IN_DAYS = Environment.GetEnvironmentVariable("JWT_REFRESH_TOKEN_VALIDITY_IN_DAYS") ?? config["EnvironmentConfig:JwtRefreshTokenValidityInDays"] ?? "30";

        // Encryption environment variables
        var AES_ENCRYPTION_KEY = GetRequiredEnvVar("AES_ENCRYPTION_KEY");
        var AES_INITIALIZATION_VECTOR = GetRequiredEnvVar("AES_INITIALIZATION_VECTOR");

        // Single sign-on environment variables
        var MICROSOFT_SSO_ENABLED = bool.Parse(Environment.GetEnvironmentVariable("MICROSOFT_SSO_ENABLED") ?? config["EnvironmentConfig:MicrosoftSsoEnabled"] ?? "false");
        var MICROSOFT_SSO_CLIENT_ID = Environment.GetEnvironmentVariable("MICROSOFT_SSO_CLIENT_ID") ?? string.Empty;
        var MICROSOFT_SSO_CLIENT_SECRET = Environment.GetEnvironmentVariable("MICROSOFT_SSO_CLIENT_SECRET") ?? string.Empty;
        var GOOGLE_SSO_CLIENT_ID = Environment.GetEnvironmentVariable("GOOGLE_SSO_CLIENT_ID") ?? string.Empty;
        var GOOGLE_SSO_CLIENT_SECRET = Environment.GetEnvironmentVariable("GOOGLE_SSO_CLIENT_SECRET") ?? string.Empty;

        // Social sign-in environment variables
        var GOOGLE_OAUTH_CLIENT_ID = Environment.GetEnvironmentVariable("GOOGLE_OAUTH_CLIENT_ID") ?? string.Empty;
        var GOOGLE_OAUTH_CLIENT_SECRET = Environment.GetEnvironmentVariable("GOOGLE_OAUTH_CLIENT_SECRET") ?? string.Empty;
        var GITHUB_OAUTH_CLIENT_ID = Environment.GetEnvironmentVariable("GITHUB_OAUTH_CLIENT_ID") ?? string.Empty;
        var GITHUB_OAUTH_CLIENT_SECRET = Environment.GetEnvironmentVariable("GITHUB_OAUTH_CLIENT_SECRET") ?? string.Empty;

        // SMTP environment variables
        var SMTP_HOST = Environment.GetEnvironmentVariable("SMTP_HOST") ?? string.Empty;
        var SMTP_PORT = Environment.GetEnvironmentVariable("SMTP_PORT") ?? "0";
        var SMTP_USER = Environment.GetEnvironmentVariable("SMTP_USER") ?? string.Empty;
        var SMTP_PASSWORD = Environment.GetEnvironmentVariable("SMTP_PASSWORD") ?? string.Empty;
        var SMTP_MAIL_FROM_NAME = Environment.GetEnvironmentVariable("SMTP_MAIL_FROM_NAME") ?? string.Empty;
        var SMTP_MAIL_FROM_ADDRESS = Environment.GetEnvironmentVariable("SMTP_MAIL_FROM_ADDRESS") ?? string.Empty;

        // LLM and AI service environment variables
        var OPENAI_API_KEY = Environment.GetEnvironmentVariable("OPENAI_API_KEY") ?? string.Empty;
        var DEEPINFRA_API_KEY = Environment.GetEnvironmentVariable("DEEPINFRA_API_KEY") ?? string.Empty;
        var GEMINI_API_KEY = Environment.GetEnvironmentVariable("GEMINI_API_KEY") ?? string.Empty;
        var OPENROUTER_API_KEY = Environment.GetEnvironmentVariable("OPENROUTER_API_KEY") ?? string.Empty;

        var CUSTOM_API_KEY = Environment.GetEnvironmentVariable("CUSTOM_API_KEY") ?? string.Empty;

        // Deployment branding (self-hosted white-label). All values are optional; any value left
        // unset falls back to the built-in Avintra/Aventisia defaults on the client. Invalid
        // colors/URLs/oversized text are dropped with a warning so a bad value cannot break the UI.
        var BRANDING_APP_NAME = NormalizeOptional("BRANDING_APP_NAME", Environment.GetEnvironmentVariable("BRANDING_APP_NAME"), BrandingNameMaxLength);
        var BRANDING_COMPANY_NAME = NormalizeOptional("BRANDING_COMPANY_NAME", Environment.GetEnvironmentVariable("BRANDING_COMPANY_NAME"), BrandingNameMaxLength);
        var BRANDING_COMPANY_LOGO_URL_LIGHT = SanitizeBrandingUrl("BRANDING_COMPANY_LOGO_URL_LIGHT", Environment.GetEnvironmentVariable("BRANDING_COMPANY_LOGO_URL_LIGHT"), APP_BASE_URL);
        var BRANDING_COMPANY_LOGO_URL_DARK = SanitizeBrandingUrl("BRANDING_COMPANY_LOGO_URL_DARK", Environment.GetEnvironmentVariable("BRANDING_COMPANY_LOGO_URL_DARK"), APP_BASE_URL);
        var BRANDING_PRODUCT_LOGO_URL_LIGHT = SanitizeBrandingUrl("BRANDING_PRODUCT_LOGO_URL_LIGHT", Environment.GetEnvironmentVariable("BRANDING_PRODUCT_LOGO_URL_LIGHT"), APP_BASE_URL);
        var BRANDING_PRODUCT_LOGO_URL_DARK = SanitizeBrandingUrl("BRANDING_PRODUCT_LOGO_URL_DARK", Environment.GetEnvironmentVariable("BRANDING_PRODUCT_LOGO_URL_DARK"), APP_BASE_URL);
        var BRANDING_SHORT_LOGO_URL_LIGHT = SanitizeBrandingUrl("BRANDING_SHORT_LOGO_URL_LIGHT", Environment.GetEnvironmentVariable("BRANDING_SHORT_LOGO_URL_LIGHT"), APP_BASE_URL);
        var BRANDING_SHORT_LOGO_URL_DARK = SanitizeBrandingUrl("BRANDING_SHORT_LOGO_URL_DARK", Environment.GetEnvironmentVariable("BRANDING_SHORT_LOGO_URL_DARK"), APP_BASE_URL);
        var BRANDING_FAVICON_URL_LIGHT = SanitizeBrandingUrl("BRANDING_FAVICON_URL_LIGHT", Environment.GetEnvironmentVariable("BRANDING_FAVICON_URL_LIGHT"), APP_BASE_URL);
        var BRANDING_FAVICON_URL_DARK = SanitizeBrandingUrl("BRANDING_FAVICON_URL_DARK", Environment.GetEnvironmentVariable("BRANDING_FAVICON_URL_DARK"), APP_BASE_URL);
        var BRANDING_BACKGROUND_COLOR = SanitizeBrandingColor("BRANDING_BACKGROUND_COLOR", Environment.GetEnvironmentVariable("BRANDING_BACKGROUND_COLOR"));
        var BRANDING_FOREGROUND_COLOR = SanitizeBrandingColor("BRANDING_FOREGROUND_COLOR", Environment.GetEnvironmentVariable("BRANDING_FOREGROUND_COLOR"));
        var BRANDING_PRIMARY_COLOR = SanitizeBrandingColor("BRANDING_PRIMARY_COLOR", Environment.GetEnvironmentVariable("BRANDING_PRIMARY_COLOR"));
        var BRANDING_PRIMARY_FOREGROUND_COLOR = SanitizeBrandingColor("BRANDING_PRIMARY_FOREGROUND_COLOR", Environment.GetEnvironmentVariable("BRANDING_PRIMARY_FOREGROUND_COLOR"));
        var BRANDING_SECONDARY_COLOR = SanitizeBrandingColor("BRANDING_SECONDARY_COLOR", Environment.GetEnvironmentVariable("BRANDING_SECONDARY_COLOR"));
        var BRANDING_SECONDARY_FOREGROUND_COLOR = SanitizeBrandingColor("BRANDING_SECONDARY_FOREGROUND_COLOR", Environment.GetEnvironmentVariable("BRANDING_SECONDARY_FOREGROUND_COLOR"));
        var BRANDING_ACCENT_COLOR = SanitizeBrandingColor("BRANDING_ACCENT_COLOR", Environment.GetEnvironmentVariable("BRANDING_ACCENT_COLOR"));
        var BRANDING_ACCENT_FOREGROUND_COLOR = SanitizeBrandingColor("BRANDING_ACCENT_FOREGROUND_COLOR", Environment.GetEnvironmentVariable("BRANDING_ACCENT_FOREGROUND_COLOR"));

        // Community deployments are self-hosted open-source copies: env values alone must never
        // enable SSO or branding. Only a valid GlobalAdmin tenant/instance (non-community) with
        // explicit SsoAllowed/BrandingAllowed flags may offer them. Enforcement happens below
        // after GlobalAdmin metadata is resolved.

        // Internal service URLs environment variables
        var ACCOUNTS_API_BASE_URL = Environment.GetEnvironmentVariable("ACCOUNTS_API_BASE_URL") ?? config["EnvironmentConfig:AccountsApiBaseUrl"] ?? "http://accounts-apis:4000";
        var WORKSPACE_API_BASE_URL = Environment.GetEnvironmentVariable("WORKSPACE_API_BASE_URL") ?? config["EnvironmentConfig:WorkspaceApiBaseUrl"] ?? "http://workspace-apis:4001";
        var LLMPIPELINE_API_BASE_URL = Environment.GetEnvironmentVariable("LLMPIPELINE_API_BASE_URL") ?? config["EnvironmentConfig:LlmPipelineApiBaseUrl"] ?? "http://llmpipeline-apis:4003";
        var CAMEL_API_BASE_URL = Environment.GetEnvironmentVariable("CAMEL_API_BASE_URL") ?? config["EnvironmentConfig:CamelApiBaseUrl"] ?? "http://camel-connector-harness:4005";
        var CORSAIR_API_BASE_URL = Environment.GetEnvironmentVariable("CORSAIR_API_BASE_URL") ?? config["EnvironmentConfig:CorsairApiBaseUrl"] ?? "http://corsair:4006";
        // Public OAuth redirect URI must use the generic "integration" proxy path so end users
        // never see the internal "corsair" service name in browser URLs.
        var configuredCorsairRedirectUri = Environment.GetEnvironmentVariable("CORSAIR_REDIRECT_URI") ?? config["EnvironmentConfig:CorsairRedirectUri"];
        var CORSAIR_REDIRECT_URI = configuredCorsairRedirectUri ?? $"https://{APP_BASE_URL}/workspace/api/integration/oauth-callback";
        if (!isLocalhostEnvironment && string.IsNullOrWhiteSpace(configuredCorsairRedirectUri))
        {
            Console.Error.WriteLine("CORSAIR_REDIRECT_URI is not configured; using the local development OAuth callback.");
        }

        // Sales and support emails environment variable
        var SALES_EMAILS = Environment.GetEnvironmentVariable("SALES_EMAILS") ?? config["EnvironmentConfig:SalesEmails"] ?? string.Empty;

        // Voice session settings environment variables
        var MAX_ACTIVE_VOICE_SESSIONS_PER_USER = Environment.GetEnvironmentVariable("MAX_ACTIVE_VOICE_SESSIONS_PER_USER") ?? config["EnvironmentConfig:MaxActiveVoiceSessionsPerUser"] ?? "5";
        var MAX_ACTIVE_VOICE_SESSIONS_PER_TENANT = Environment.GetEnvironmentVariable("MAX_ACTIVE_VOICE_SESSIONS_PER_TENANT") ?? config["EnvironmentConfig:MaxActiveVoiceSessionsPerTenant"] ?? "25";
        var configuredVoiceTelephonyBaseUrl = Environment.GetEnvironmentVariable("VOICE_TELEPHONY_PUBLIC_BASE_URL")
            ?? config["EnvironmentConfig:VoiceTelephonyPublicBaseUrl"];
        // IMPORTANT NOTE: the nginx workspace prefix is part of the public webhook URL,
        // so it cannot be derived from AppBaseUrl alone.
        var VOICE_TELEPHONY_PUBLIC_BASE_URL = ResolveVoiceTelephonyBaseUrl(configuredVoiceTelephonyBaseUrl, APP_BASE_URL);
        var configuredVoiceTelephonyStreamUrl = Environment.GetEnvironmentVariable("VOICE_TELEPHONY_STREAM_URL")
            ?? config["EnvironmentConfig:VoiceTelephonyStreamUrl"];
        // IMPORTANT NOTE: Twilio rejects a media-stream URL that is not a websocket origin.
        var VOICE_TELEPHONY_STREAM_URL = ResolveVoiceTelephonyStreamUrl(configuredVoiceTelephonyStreamUrl);

        var VOICE_WIDGET_SESSIONS_PER_KEY_PER_HOUR = Environment.GetEnvironmentVariable("VOICE_WIDGET_SESSIONS_PER_KEY_PER_HOUR") ?? config["EnvironmentConfig:VoiceWidgetSessionsPerKeyPerHour"] ?? "30";
        var VOICE_WIDGET_SESSIONS_PER_TENANT_PER_HOUR = Environment.GetEnvironmentVariable("VOICE_WIDGET_SESSIONS_PER_TENANT_PER_HOUR") ?? config["EnvironmentConfig:VoiceWidgetSessionsPerTenantPerHour"] ?? "120";
        var VOICE_PHONE_CALLS_PER_TENANT_PER_HOUR = Environment.GetEnvironmentVariable("VOICE_PHONE_CALLS_PER_TENANT_PER_HOUR") ?? config["EnvironmentConfig:VoicePhoneCallsPerTenantPerHour"] ?? "60";
        var VOICE_PHONE_CALLS_PER_USER_PER_HOUR = Environment.GetEnvironmentVariable("VOICE_PHONE_CALLS_PER_USER_PER_HOUR") ?? config["EnvironmentConfig:VoicePhoneCallsPerUserPerHour"] ?? "10";

        // Identity and security settings environment variables
        var MAX_ACTIVE_SESSION_ALLOWED = Environment.GetEnvironmentVariable("MAX_ACTIVE_SESSION_ALLOWED") ?? config["EnvironmentConfig:MaxActiveSessionAllowed"] ?? "50";
        var OBSOLETE_PWD_RETAIN_LIMIT = Environment.GetEnvironmentVariable("OBSOLETE_PWD_RETAIN_LIMIT") ?? config["EnvironmentConfig:ObsoletePwdRetainLimit"] ?? "5";
        var DEFAULT_LOCKOUT_TIME_SPAN_IN_MINUTES = Environment.GetEnvironmentVariable("DEFAULT_LOCKOUT_TIME_SPAN_IN_MINUTES") ?? config["EnvironmentConfig:DefaultLockoutTimeSpanInMinutes"] ?? "10";
        var LOCKOUT_MAX_FAILED_ACCESS_ATTEMPTS = Environment.GetEnvironmentVariable("LOCKOUT_MAX_FAILED_ACCESS_ATTEMPTS") ?? config["EnvironmentConfig:LockoutMaxFailedAccessAttempts"] ?? "3";

        // OTP settings environment variables
        var OTP_VALIDITY_IN_MINUTES = Environment.GetEnvironmentVariable("OTP_VALIDITY_IN_MINUTES") ?? config["EnvironmentConfig:OtpValidityInMinutes"] ?? "5";
        var OTP_NUMBER_OF_CHARACTERS = Environment.GetEnvironmentVariable("OTP_NUMBER_OF_CHARACTERS") ?? config["EnvironmentConfig:OtpNumberOfCharacters"] ?? "6";
        var OTP_IS_ALPHA_NUMERIC = Environment.GetEnvironmentVariable("OTP_IS_ALPHA_NUMERIC") ?? config["EnvironmentConfig:OtpIsAlphaNumeric"] ?? "false";

        // Fetch tenant and instance metadata from GlobalAdmin API (paid on-prem deployments only).
        // Community deployments skip this entirely: the type is fixed locally and SSO/branding
        // stay disabled. Self-hosted copies must register with GlobalAdmin to obtain a tenant
        // key; env values alone never enable these features.
        string ON_PREM_TENANT_TYPE;
        string ON_PREM_TENANT_NAME;
        string ON_PREM_INSTANCE_TYPE;
        DateTime ON_PREM_CONTRACT_START;
        DateTime ON_PREM_CONTRACT_END;
        int ON_PREM_EXECUTION_TIME_ALLOWED;
        bool ON_PREM_EXECUTION_DISABLED;
        bool ON_PREM_LOGIN_DISABLED;
        bool SSO_ALLOWED;
        bool BRANDING_ALLOWED;

        if (isCommunityDeployment)
        {
            ON_PREM_TENANT_TYPE = OnPremTenantTypesEnum.Community.ToString();
            ON_PREM_TENANT_NAME = string.Empty;
            ON_PREM_INSTANCE_TYPE = string.Empty;
            ON_PREM_CONTRACT_START = DateTime.MinValue;
            ON_PREM_CONTRACT_END = DateTime.MinValue;
            ON_PREM_EXECUTION_TIME_ALLOWED = 0;
            ON_PREM_EXECUTION_DISABLED = false;
            ON_PREM_LOGIN_DISABLED = false;
            SSO_ALLOWED = false;
            BRANDING_ALLOWED = false;
        }
        else
        {
            var globalAdminApiBaseUrl = Guard.Against.NullOrWhiteSpace(config["AppDefaultConfig:GlobalAdminApiBaseUrl"], message: "GlobalAdminApiUrl configuration cannot be null or empty");
            var tenantValidationInfo = FetchOnPremTenantMetaDataAsync(globalAdminApiBaseUrl, ON_PREM_TENANT_ID, ON_PREM_INSTANCE_KEY).GetAwaiter().GetResult();
            ON_PREM_TENANT_TYPE = tenantValidationInfo.TenantType;
            ON_PREM_TENANT_NAME = tenantValidationInfo.TenantName;
            ON_PREM_INSTANCE_TYPE = tenantValidationInfo.InstanceType;
            ON_PREM_CONTRACT_START = tenantValidationInfo.ContractStart;
            ON_PREM_CONTRACT_END = tenantValidationInfo.ContractEnd;
            ON_PREM_EXECUTION_TIME_ALLOWED = tenantValidationInfo.ExecutionTimeAllowed;
            ON_PREM_EXECUTION_DISABLED = tenantValidationInfo.ExecutionDisabled;
            ON_PREM_LOGIN_DISABLED = tenantValidationInfo.LoginDisabled;
            SSO_ALLOWED = tenantValidationInfo.SsoAllowed;
            BRANDING_ALLOWED = tenantValidationInfo.BrandingAllowed;
        }

        Console.WriteLine($"On-prem edition detected: {ON_PREM_TENANT_TYPE}.");

        if (isCommunityDeployment)
        {
            if (MICROSOFT_SSO_ENABLED || !string.IsNullOrWhiteSpace(MICROSOFT_SSO_CLIENT_ID) || !string.IsNullOrWhiteSpace(MICROSOFT_SSO_CLIENT_SECRET))
            {
                Console.Error.WriteLine("Single sign-on is restricted for the Community edition; ignoring MICROSOFT_SSO_* values. Register with GlobalAdmin to enable it.");
            }

            MICROSOFT_SSO_ENABLED = false;
            MICROSOFT_SSO_CLIENT_ID = string.Empty;
            MICROSOFT_SSO_CLIENT_SECRET = string.Empty;

            var configuredBrandingValues = new[]
            {
                BRANDING_APP_NAME,
                BRANDING_COMPANY_NAME,
                BRANDING_COMPANY_LOGO_URL_LIGHT,
                BRANDING_COMPANY_LOGO_URL_DARK,
                BRANDING_PRODUCT_LOGO_URL_LIGHT,
                BRANDING_PRODUCT_LOGO_URL_DARK,
                BRANDING_SHORT_LOGO_URL_LIGHT,
                BRANDING_SHORT_LOGO_URL_DARK,
                BRANDING_FAVICON_URL_LIGHT,
                BRANDING_FAVICON_URL_DARK,
                BRANDING_BACKGROUND_COLOR,
                BRANDING_FOREGROUND_COLOR,
                BRANDING_PRIMARY_COLOR,
                BRANDING_PRIMARY_FOREGROUND_COLOR,
                BRANDING_SECONDARY_COLOR,
                BRANDING_SECONDARY_FOREGROUND_COLOR,
                BRANDING_ACCENT_COLOR,
                BRANDING_ACCENT_FOREGROUND_COLOR
            };

            if (configuredBrandingValues.Any(value => value != null))
            {
                Console.Error.WriteLine("Branding is restricted for the Community edition; ignoring BRANDING_* values. Register with GlobalAdmin to enable it.");
            }

            BRANDING_APP_NAME = null;
            BRANDING_COMPANY_NAME = null;
            BRANDING_COMPANY_LOGO_URL_LIGHT = null;
            BRANDING_COMPANY_LOGO_URL_DARK = null;
            BRANDING_PRODUCT_LOGO_URL_LIGHT = null;
            BRANDING_PRODUCT_LOGO_URL_DARK = null;
            BRANDING_SHORT_LOGO_URL_LIGHT = null;
            BRANDING_SHORT_LOGO_URL_DARK = null;
            BRANDING_FAVICON_URL_LIGHT = null;
            BRANDING_FAVICON_URL_DARK = null;
            BRANDING_BACKGROUND_COLOR = null;
            BRANDING_FOREGROUND_COLOR = null;
            BRANDING_PRIMARY_COLOR = null;
            BRANDING_PRIMARY_FOREGROUND_COLOR = null;
            BRANDING_SECONDARY_COLOR = null;
            BRANDING_SECONDARY_FOREGROUND_COLOR = null;
            BRANDING_ACCENT_COLOR = null;
            BRANDING_ACCENT_FOREGROUND_COLOR = null;
        }

        // Rozorpay payment gateway environment variables (Only if enabled and tenant type is Commercial)
        var RAZORPAY_ENABLED = bool.Parse(Environment.GetEnvironmentVariable("RAZORPAY_ENABLED") ?? config["EnvironmentConfig:RazorpayEnabled"] ?? "false");
        string RAZORPAY_KEY_ID = string.Empty;
        string RAZORPAY_KEY_SECRET = string.Empty;
        string RAZORPAY_WEBHOOK_SECRET = string.Empty;
        if (RAZORPAY_ENABLED && ON_PREM_TENANT_TYPE == OnPremTenantTypesEnum.Commercial.ToString())
        {
            RAZORPAY_KEY_ID = GetRequiredEnvVar("RAZORPAY_KEY_ID");
            RAZORPAY_KEY_SECRET = GetRequiredEnvVar("RAZORPAY_KEY_SECRET");
            RAZORPAY_WEBHOOK_SECRET = GetRequiredEnvVar("RAZORPAY_WEBHOOK_SECRET");
        }

        // CORS origins configuration
        var EXTRA_CORS_ORIGINS = Environment.GetEnvironmentVariable("EXTRA_CORS_ORIGINS") ?? string.Empty;
        var CORS_ORIGINS = string.Join(
            ';',
            new[] { $"https://{APP_BASE_URL}", EXTRA_CORS_ORIGINS }
                .SelectMany(origins => origins.Split(';', StringSplitOptions.RemoveEmptyEntries))
                .Select(origin => origin.Trim())
                .Where(origin => origin.Length > 0)
                .Distinct());

        // Allowed hosts configuration
        var EXTRA_ALLOWED_HOSTS = Environment.GetEnvironmentVariable("EXTRA_ALLOWED_HOSTS") ?? string.Empty;
        var SERVICE_HOSTS = new[] { ACCOUNTS_API_BASE_URL, WORKSPACE_API_BASE_URL, LLMPIPELINE_API_BASE_URL, CAMEL_API_BASE_URL, CORSAIR_API_BASE_URL }
            .Select(url => Uri.TryCreate(url, UriKind.Absolute, out var uri) ? uri.Host : string.Empty)
            .Where(host => host.Length > 0);
        var ALLOWED_HOSTS = string.Join(
            ';',
            new[] { "localhost", APP_BASE_URL }
                .Concat(SERVICE_HOSTS)
                .Concat(EXTRA_ALLOWED_HOSTS.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
                .Distinct());

        // Build new configuration with sensitive data from environment variables
        return new ConfigurationBuilder()
            .AddConfiguration(config)
            .AddInMemoryCollection(
                new Dictionary<string, string?>
                {
                    { "EnvironmentConfig:AppBaseUrl", APP_BASE_URL },
                    { "EnvironmentConfig:OnPremTenantId", ON_PREM_TENANT_ID },
                    { "EnvironmentConfig:OnPremInstanceKey", ON_PREM_INSTANCE_KEY },
                    { "EnvironmentConfig:OnPremAdminEmail", ON_PREM_ADMIN_EMAIL },

                    { "EnvironmentConfig:OnPremTenantType", ON_PREM_TENANT_TYPE },
                    { "EnvironmentConfig:OnPremTenantName", ON_PREM_TENANT_NAME },
                    { "EnvironmentConfig:OnPremInstanceType", ON_PREM_INSTANCE_TYPE },
                    { "EnvironmentConfig:OnPremContractStart", ON_PREM_CONTRACT_START.ToString("O") },
                    { "EnvironmentConfig:OnPremContractEnd", ON_PREM_CONTRACT_END.ToString("O") },
                    { "EnvironmentConfig:OnPremExecutionTimeAllowed", ON_PREM_EXECUTION_TIME_ALLOWED.ToString() },
                    { "EnvironmentConfig:OnPremExecutionDisabled", ON_PREM_EXECUTION_DISABLED.ToString() },
                    { "EnvironmentConfig:OnPremLoginDisabled", ON_PREM_LOGIN_DISABLED.ToString() },

                    { "EnvironmentConfig:PostgresqlHost", POSTGRESQL_HOST },
                    { "EnvironmentConfig:PostgresqlPort", POSTGRESQL_PORT },
                    { "EnvironmentConfig:PostgresqlUsername", POSTGRESQL_USERNAME },
                    { "EnvironmentConfig:PostgresqlPassword", POSTGRESQL_PASSWORD },
                    { "EnvironmentConfig:PostgresqlAccountsDbName", POSTGRESQL_ACCOUNTS_DB_NAME },
                    { "EnvironmentConfig:PostgresqlWorkspaceDbName", POSTGRESQL_WORKSPACE_DB_NAME },
                    { "EnvironmentConfig:AzureBlobStorageConnectionString", AZURE_BLOB_STORAGE_CONNECTION_STRING },

                    { "EnvironmentConfig:MicrosoftSsoEnabled", MICROSOFT_SSO_ENABLED.ToString() },
                    { "EnvironmentConfig:MicrosoftSsoClientId", MICROSOFT_SSO_CLIENT_ID },
                    { "EnvironmentConfig:MicrosoftSsoClientSecret", MICROSOFT_SSO_CLIENT_SECRET },
                    { "EnvironmentConfig:GoogleSsoClientId", GOOGLE_SSO_CLIENT_ID },
                    { "EnvironmentConfig:GoogleSsoClientSecret", GOOGLE_SSO_CLIENT_SECRET },
                    { "EnvironmentConfig:GoogleOAuthClientId", GOOGLE_OAUTH_CLIENT_ID },
                    { "EnvironmentConfig:GoogleOAuthClientSecret", GOOGLE_OAUTH_CLIENT_SECRET },
                    { "EnvironmentConfig:GitHubOAuthClientId", GITHUB_OAUTH_CLIENT_ID },
                    { "EnvironmentConfig:GitHubOAuthClientSecret", GITHUB_OAUTH_CLIENT_SECRET },
                    { "EnvironmentConfig:SsoAllowed", SSO_ALLOWED.ToString() },
                    { "EnvironmentConfig:BrandingAllowed", BRANDING_ALLOWED.ToString() },

                    { "EnvironmentConfig:JwtSecretKey", JWT_SECRET_KEY },
                    { "EnvironmentConfig:JwtValidityInMinutes", JWT_VALIDITY_IN_MINUTES },
                    { "EnvironmentConfig:JwtRefreshTokenValidityInDays", JWT_REFRESH_TOKEN_VALIDITY_IN_DAYS },

                    { "EnvironmentConfig:SmtpHost", SMTP_HOST },
                    { "EnvironmentConfig:SmtpPort", SMTP_PORT },
                    { "EnvironmentConfig:SmtpUser", SMTP_USER },
                    { "EnvironmentConfig:SmtpPassword", SMTP_PASSWORD },
                    { "EnvironmentConfig:SmtpMailFromName", SMTP_MAIL_FROM_NAME },
                    { "EnvironmentConfig:SmtpMailFromAddress", SMTP_MAIL_FROM_ADDRESS },

                    { "EnvironmentConfig:AesEncryptionKey", AES_ENCRYPTION_KEY },
                    { "EnvironmentConfig:AesInitializationVector", AES_INITIALIZATION_VECTOR },

                    { "EnvironmentConfig:RazorpayEnabled", RAZORPAY_ENABLED.ToString() },
                    { "EnvironmentConfig:RazorpayKeyId", RAZORPAY_KEY_ID },
                    { "EnvironmentConfig:RazorpayKeySecret", RAZORPAY_KEY_SECRET },
                    { "EnvironmentConfig:RazorpayWebhookSecret", RAZORPAY_WEBHOOK_SECRET },

                    { "EnvironmentConfig:OpenAiApiKey", OPENAI_API_KEY },
                    { "EnvironmentConfig:DeepInfraApiKey", DEEPINFRA_API_KEY },
                    { "EnvironmentConfig:GeminiApiKey", GEMINI_API_KEY },
                    { "EnvironmentConfig:OpenRouterApiKey", OPENROUTER_API_KEY },

                    { "EnvironmentConfig:CUSTOM_API_KEY", CUSTOM_API_KEY },

                    { "EnvironmentConfig:BrandingAppName", BRANDING_APP_NAME },
                    { "EnvironmentConfig:BrandingCompanyName", BRANDING_COMPANY_NAME },
                    { "EnvironmentConfig:BrandingCompanyLogoUrlLight", BRANDING_COMPANY_LOGO_URL_LIGHT },
                    { "EnvironmentConfig:BrandingCompanyLogoUrlDark", BRANDING_COMPANY_LOGO_URL_DARK },
                    { "EnvironmentConfig:BrandingProductLogoUrlLight", BRANDING_PRODUCT_LOGO_URL_LIGHT },
                    { "EnvironmentConfig:BrandingProductLogoUrlDark", BRANDING_PRODUCT_LOGO_URL_DARK },
                    { "EnvironmentConfig:BrandingShortLogoUrlLight", BRANDING_SHORT_LOGO_URL_LIGHT },
                    { "EnvironmentConfig:BrandingShortLogoUrlDark", BRANDING_SHORT_LOGO_URL_DARK },
                    { "EnvironmentConfig:BrandingFaviconUrlLight", BRANDING_FAVICON_URL_LIGHT },
                    { "EnvironmentConfig:BrandingFaviconUrlDark", BRANDING_FAVICON_URL_DARK },
                    { "EnvironmentConfig:BrandingBackgroundColor", BRANDING_BACKGROUND_COLOR },
                    { "EnvironmentConfig:BrandingForegroundColor", BRANDING_FOREGROUND_COLOR },
                    { "EnvironmentConfig:BrandingPrimaryColor", BRANDING_PRIMARY_COLOR },
                    { "EnvironmentConfig:BrandingPrimaryForegroundColor", BRANDING_PRIMARY_FOREGROUND_COLOR },
                    { "EnvironmentConfig:BrandingSecondaryColor", BRANDING_SECONDARY_COLOR },
                    { "EnvironmentConfig:BrandingSecondaryForegroundColor", BRANDING_SECONDARY_FOREGROUND_COLOR },
                    { "EnvironmentConfig:BrandingAccentColor", BRANDING_ACCENT_COLOR },
                    { "EnvironmentConfig:BrandingAccentForegroundColor", BRANDING_ACCENT_FOREGROUND_COLOR },

                    { "EnvironmentConfig:AccountsApiBaseUrl", ACCOUNTS_API_BASE_URL.TrimEnd('/') },
                    { "EnvironmentConfig:WorkspaceApiBaseUrl", WORKSPACE_API_BASE_URL.TrimEnd('/') },
                    { "EnvironmentConfig:LlmPipelineApiBaseUrl", LLMPIPELINE_API_BASE_URL.TrimEnd('/') },
                    { "EnvironmentConfig:CamelApiBaseUrl", CAMEL_API_BASE_URL.TrimEnd('/') },
                    { "EnvironmentConfig:CorsairApiBaseUrl", CORSAIR_API_BASE_URL.TrimEnd('/') },
                    { "EnvironmentConfig:CorsairRedirectUri", CORSAIR_REDIRECT_URI },

                    { "EnvironmentConfig:SalesEmails", SALES_EMAILS },

                    { "EnvironmentConfig:MaxActiveVoiceSessionsPerUser", MAX_ACTIVE_VOICE_SESSIONS_PER_USER },
                    { "EnvironmentConfig:MaxActiveVoiceSessionsPerTenant", MAX_ACTIVE_VOICE_SESSIONS_PER_TENANT },
                    { "EnvironmentConfig:VoiceTelephonyPublicBaseUrl", VOICE_TELEPHONY_PUBLIC_BASE_URL },
                    { "EnvironmentConfig:VoiceTelephonyStreamUrl", VOICE_TELEPHONY_STREAM_URL },
                    { "EnvironmentConfig:VoiceWidgetSessionsPerKeyPerHour", VOICE_WIDGET_SESSIONS_PER_KEY_PER_HOUR },
                    { "EnvironmentConfig:VoiceWidgetSessionsPerTenantPerHour", VOICE_WIDGET_SESSIONS_PER_TENANT_PER_HOUR },
                    { "EnvironmentConfig:VoicePhoneCallsPerTenantPerHour", VOICE_PHONE_CALLS_PER_TENANT_PER_HOUR },
                    { "EnvironmentConfig:VoicePhoneCallsPerUserPerHour", VOICE_PHONE_CALLS_PER_USER_PER_HOUR },

                    { "EnvironmentConfig:MaxActiveSessionAllowed", MAX_ACTIVE_SESSION_ALLOWED },
                    { "EnvironmentConfig:ObsoletePwdRetainLimit", OBSOLETE_PWD_RETAIN_LIMIT },
                    { "EnvironmentConfig:DefaultLockoutTimeSpanInMinutes", DEFAULT_LOCKOUT_TIME_SPAN_IN_MINUTES },
                    { "EnvironmentConfig:LockoutMaxFailedAccessAttempts", LOCKOUT_MAX_FAILED_ACCESS_ATTEMPTS },

                    { "EnvironmentConfig:OtpValidityInMinutes", OTP_VALIDITY_IN_MINUTES },
                    { "EnvironmentConfig:OtpNumberOfCharacters", OTP_NUMBER_OF_CHARACTERS },
                    { "EnvironmentConfig:OtpIsAlphaNumeric", OTP_IS_ALPHA_NUMERIC },

                    { "EnvironmentConfig:CorsOrigins", CORS_ORIGINS },

                    { "AllowedHosts", ALLOWED_HOSTS }
                }
            )
            .Build();
    }

    /// <summary>
    /// Normalizes an optional string value: trims it, treats blank as null, and drops values
    /// longer than <paramref name="maxLength"/> with a warning.
    /// </summary>
    private static string? NormalizeOptional(string key, string? value, int maxLength = int.MaxValue)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
        }

        var normalizedValue = value.Trim();
        if (normalizedValue.Length > maxLength)
        {
            Console.Error.WriteLine(
                $"{key} exceeds {maxLength} characters; ignoring the value and using the default branding."
            );
            return null;
        }

        return normalizedValue;
    }

    /// <summary>
    /// Validates an optional branding URL: absolute HTTPS, served from the <c>APP_BASE_URL</c> host,
    /// one of its subdomains, or a host listed in <c>EXTRA_BRANDING_HOSTS</c>. Anything else is
    /// dropped with a warning so the client falls back to defaults.
    /// </summary>
    private static string? SanitizeBrandingUrl(string key, string? value, string appBaseUrl)
    {
        var normalizedValue = NormalizeOptional(key, value);
        if (normalizedValue == null)
        {
            return null;
        }

        // Branding assets must be served over HTTPS.
        if (!Uri.TryCreate(normalizedValue, UriKind.Absolute, out var uri) || uri.Scheme != Uri.UriSchemeHttps)
        {
            Console.Error.WriteLine(
                $"{key} must be an absolute https URL; ignoring the value and using the default branding."
            );
            return null;
        }

        // ...and from the deployment's domain (subdomains and allowlisted hosts allowed).
        if (!IsDeploymentHost(uri.Host, appBaseUrl))
        {
            Console.Error.WriteLine(
                $"{key} must be an absolute https URL hosted on {appBaseUrl}, a subdomain of it, or a host listed in EXTRA_BRANDING_HOSTS; ignoring the value and using the default branding."
            );
            return null;
        }

        return normalizedValue;
    }

    /// <summary>
    /// True when the candidate host is the deployment host, a subdomain of it, or a host (or its
    /// subdomain) listed in <c>EXTRA_BRANDING_HOSTS</c>.
    /// </summary>
    private static bool IsDeploymentHost(string candidateHost, string appBaseUrl)
    {
        var baseHost = GetHostFromValue(appBaseUrl).TrimEnd('.');
        var normalizedCandidate = candidateHost.ToLowerInvariant().TrimEnd('.');
        if (string.IsNullOrWhiteSpace(normalizedCandidate))
        {
            return false;
        }

        if (IsHostOrSubdomain(normalizedCandidate, baseHost))
        {
            return true;
        }

        return GetExtraBrandingHosts()
            .Any(extraHost => IsHostOrSubdomain(normalizedCandidate, extraHost));
    }

    /// <summary>
    /// True when the candidate host is the base host itself or a subdomain of it.
    /// </summary>
    private static bool IsHostOrSubdomain(string candidateHost, string baseHost)
    {
        return !string.IsNullOrWhiteSpace(baseHost)
            && (string.Equals(candidateHost, baseHost, StringComparison.OrdinalIgnoreCase)
                || candidateHost.EndsWith("." + baseHost, StringComparison.OrdinalIgnoreCase));
    }

    /// <summary>
    /// The opted-in extra branding hosts from <c>EXTRA_BRANDING_HOSTS</c>, or an empty list.
    /// </summary>
    private static string[] GetExtraBrandingHosts()
    {
        var configuredHosts = Environment.GetEnvironmentVariable("EXTRA_BRANDING_HOSTS");
        if (string.IsNullOrWhiteSpace(configuredHosts))
        {
            return Array.Empty<string>();
        }

        return configuredHosts
            .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            .Select(host => host.ToLowerInvariant())
            .ToArray();
    }

    /// <summary>
    /// Extracts the bare host from a deployment base URL value, which may be a bare host,
    /// a host:port, or a full URL.
    /// </summary>
    private static string GetHostFromValue(string value)
    {
        var candidate = value.Trim();

        // Accept full URLs as well as bare hosts.
        if (Uri.TryCreate(candidate, UriKind.Absolute, out var uri) && !string.IsNullOrWhiteSpace(uri.Host))
        {
            return uri.Host;
        }

        var hostPart = candidate.Split('/')[0];
        return hostPart.Split(':')[0].ToLowerInvariant();
    }

    /// <summary>
    /// Validates an optional branding CSS color (hex, rgb() or rgba()). An invalid value is
    /// dropped with a warning so the client falls back to defaults.
    /// </summary>
    private static string? SanitizeBrandingColor(string key, string? value)
    {
        var normalizedValue = NormalizeOptional(key, value);
        if (normalizedValue == null)
        {
            return null;
        }

        if (BrandingHexColorRegex.IsMatch(normalizedValue) ||
            BrandingRgbColorRegex.IsMatch(normalizedValue) ||
            BrandingRgbaColorRegex.IsMatch(normalizedValue))
        {
            return normalizedValue;
        }

        Console.Error.WriteLine(
            $"{key} is not a valid hex, rgb() or rgba() color; ignoring the value and using the default branding."
        );
        return null;
    }

    /// <summary>
    /// Resolves the deployment edition from the on-prem identity settings. Both values present
    /// means a paid deployment validated by GlobalAdmin; both absent means Community. Exactly one
    /// present refuses to start as a likely misconfiguration.
    /// </summary>
    private static bool ResolveIsCommunityDeployment(string onPremTenantId, string onPremInstanceKey)
    {
        var hasTenantId = !string.IsNullOrWhiteSpace(onPremTenantId);
        var hasInstanceKey = !string.IsNullOrWhiteSpace(onPremInstanceKey);

        if (hasTenantId && hasInstanceKey)
        {
            return false;
        }

        if (hasTenantId || hasInstanceKey)
        {
            var presentVariable = hasTenantId ? "ON_PREM_TENANT_ID" : "ON_PREM_INSTANCE_KEY";
            var missingVariable = hasTenantId ? "ON_PREM_INSTANCE_KEY" : "ON_PREM_TENANT_ID";

            throw new InvalidOperationException(
                $"Refusing to start: {presentVariable} is set but {missingVariable} is missing. Set both identity variables for a paid deployment, or unset both to run the Community edition.");
        }

        Console.Error.WriteLine(
            "No on-prem tenant identity configured; running the Community edition. Set ON_PREM_TENANT_ID and ON_PREM_INSTANCE_KEY for a paid deployment.");
        return true;
    }

    /// <summary>
    /// Helper method to get required environment variable with standard error message
    /// </summary>
    private static string GetRequiredEnvVar(string key)
    {
        return Guard.Against.NullOrWhiteSpace(
            Environment.GetEnvironmentVariable(key),
            message: $"{key} environment variable cannot be null or empty"
        );
    }

    private static void LoadDotEnvLocal()
    {
        var envLocalPath = Path.Combine(Directory.GetCurrentDirectory(), ".env.local");
        if (File.Exists(envLocalPath))
        {
            DotNetEnv.Env.Load(envLocalPath);
        }
    }

    /// <summary>
    /// Fetches tenant and instance information from the GlobalAdmin API
    /// </summary>
    private static async Task<OnPremDeploymentMetaDataDto> FetchOnPremTenantMetaDataAsync(
        string globalAdminApiBaseUrl, string ON_PREM_TENANT_ID, string ON_PREM_INSTANCE_KEY
    )
    {
        // Make HTTP request to GlobalAdmin API
        using var httpClient = new HttpClient();
        try
        {
            // Add the Tenant ID and Instance Key headers for authentication
            httpClient.DefaultRequestHeaders.Add("X-OnPrem-Tenant-Id", $"{ON_PREM_TENANT_ID}");
            httpClient.DefaultRequestHeaders.Add("X-OnPrem-Instance-Key", $"{ON_PREM_INSTANCE_KEY}");

            var request = new HttpRequestMessage(HttpMethod.Get, $"{globalAdminApiBaseUrl}/api/onprem/instance/metadata")
            {
                Version = HttpVersion.Version20,
                VersionPolicy = HttpVersionPolicy.RequestVersionOrLower
            };

            // Get tenant metadata
            var response = await httpClient.SendAsync(request);

            // Check if the response was successful
            if (!response.IsSuccessStatusCode)
            {
                var errorContent = await response.Content.ReadAsStringAsync();
                throw new InvalidOperationException(
                    $"Failed to fetch on prem tenant information from aventisia's servers. Status: {response.StatusCode}, Error: {errorContent}"
                );
            }

            // Deserialize and return the tenant validation DTO
            return Guard.Against.Null(
                (await response.Content.ReadFromJsonAsync<ServiceResponse<OnPremDeploymentMetaDataDto>>())?.Data,
                message: "Tenant validation response from GlobalAdmin API cannot be null"
            );
        }
        catch (HttpRequestException ex)
        {
            throw new InvalidOperationException(
                "Failed to connect to GlobalAdmin API. Please ensure the API is accessible.",
                ex
            );
        }
    }

    private static string ResolveVoiceTelephonyBaseUrl(string? configured, string appBaseUrl)
    {
        var derived = $"https://{appBaseUrl.Trim().TrimEnd('/')}/workspace/api";
        if (string.IsNullOrWhiteSpace(configured))
            return derived;

        var trimmed = configured.Trim().TrimEnd('/');
        return Uri.TryCreate(trimmed, UriKind.Absolute, out var uri) &&
            uri.Scheme == Uri.UriSchemeHttps
                ? trimmed
                : derived;
    }

    private static string ResolveVoiceTelephonyStreamUrl(string? configured)
    {
        if (string.IsNullOrWhiteSpace(configured))
            return string.Empty;

        var trimmed = configured.Trim();
        return Uri.TryCreate(trimmed, UriKind.Absolute, out var uri) &&
            uri.Scheme is "wss" or "ws"
                ? trimmed
                : string.Empty;
    }
}
