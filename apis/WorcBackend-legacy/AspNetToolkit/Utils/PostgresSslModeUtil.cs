namespace AspNetToolkit.Utils;

public static class PostgresSslModeUtil
{
    /// <summary>
    /// Npgsql connection-string settings for POSTGRESQL_SSL_MODE; empty when unset, which keeps Npgsql's default.
    /// </summary>
    public static string ConnectionStringSuffix()
    {
        var sslMode = Environment.GetEnvironmentVariable("POSTGRESQL_SSL_MODE")?.Trim().ToLowerInvariant();
        return sslMode switch
        {
            null or "" => string.Empty,
            "require" => ";SSL Mode=Require",
            "verify-full" => ";SSL Mode=VerifyFull",
            _ => throw new InvalidOperationException($"POSTGRESQL_SSL_MODE must be require or verify-full, not '{sslMode}'."),
        };
    }
}
