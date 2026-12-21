namespace AspNetToolkit.Utils;

/// <summary>
/// A utility class for exporting data to CSV format.
/// </summary>
public static class CsvDataExporterUtil
{
    /// <summary>
    /// Exports a collection of data to a CSV formatted byte array, encoded in UTF-8.
    /// </summary>
    /// <typeparam name="T">The type of the data objects in the collection.</typeparam>
    /// <param name="data">The collection of objects to export.</param>
    /// <param name="headers">An optional list of column headers. If null, the property's DisplayAttribute or property names will be used as headers.</param>
    /// <returns>A byte array containing the CSV data.</returns>
    public static byte[] ExportToCsvBytes<T>(IEnumerable<T> data, List<string>? headers = null)
    {
        var sb = new StringBuilder();
        var (getters, textColumns, resolvedHeaders) = BuildColumns<T>(headers);
        // Write the CSV header row
        sb.AppendLine(string.Join(",", resolvedHeaders.Select(header => EscapeCsvField(header))));

        // Write the CSV data rows
        foreach (var item in data)
        {
            var values = new string[getters.Length];
            // Use a 'for' loop to get values by index for performance
            for (int i = 0; i < getters.Length; i++)
            {
                var val = getters[i](item);
                values[i] = EscapeCsvField(val?.ToString() ?? "", textColumns[i]);
            }
            sb.AppendLine(string.Join(",", values));
        }
        return Encoding.UTF8.GetBytes(sb.ToString());
    }

    public static MemoryStream ExportToCsvMemoryStream<T>(IEnumerable<T> data, List<string>? headers = null)
    {
        var csvBytes = ExportToCsvBytes(data, headers);
        return new MemoryStream(csvBytes);
    }

    /// <summary>
    /// Writes a CSV stream row by row without holding the whole export in memory.
    /// </summary>
    public static async Task WriteCsvAsync<T>(Stream destination, IAsyncEnumerable<T> data, List<string>? headers = null)
    {
        var (getters, textColumns, resolvedHeaders) = BuildColumns<T>(headers);
        await using var writer = new StreamWriter(destination, new UTF8Encoding(false), 64 * 1024, leaveOpen: true);
        await writer.WriteLineAsync(string.Join(",", resolvedHeaders.Select(header => EscapeCsvField(header))));
        await foreach (var item in data)
        {
            var values = new string[getters.Length];
            for (int i = 0; i < getters.Length; i++)
            {
                var val = getters[i](item);
                values[i] = EscapeCsvField(val?.ToString() ?? "", textColumns[i]);
            }
            await writer.WriteLineAsync(string.Join(",", values));
        }
        await writer.FlushAsync();
    }

    private static (Func<T, object>[] Getters, bool[] TextColumns, List<string> Headers) BuildColumns<T>(List<string>? headers)
    {
        var allProperties = typeof(T).GetProperties(BindingFlags.Public | BindingFlags.Instance);
        var resolvedHeaders = headers == null || !headers.Any()
            ? allProperties.Select(p => p.GetCustomAttribute<DisplayAttribute>()?.Name ?? p.Name).ToList()
            : headers;
        var getters = allProperties
            .Select(p =>
            {
                var param = Expression.Parameter(typeof(T), "x");
                var body = Expression.Convert(Expression.Property(param, p), typeof(object));
                return Expression.Lambda<Func<T, object>>(body, param).Compile();
            })
            .ToArray();
        var textColumns = allProperties
            .Select(p => p.PropertyType == typeof(string) || p.PropertyType == typeof(object))
            .ToArray();
        return (getters, textColumns, resolvedHeaders);
    }

    /// <summary>
    /// Escapes a string field according to CSV rules.
    /// </summary>
    private static string EscapeCsvField(string field, bool neutralizeFormula = false)
    {
        if (string.IsNullOrEmpty(field))
        {
            return "";
        }

        // IMPORTANT NOTE: spreadsheet apps treat leading formula characters in text cells as formulas, so prefix them as plain text.
        if (neutralizeFormula && field.IndexOfAny(['=', '+', '-', '@', '\t', '\r']) == 0)
        {
            field = $"'{field}";
        }

        // If the field contains a comma, double-quote, or line break, it must be escaped.
        if (field.Contains(',') || field.Contains('"') || field.Contains('\n') || field.Contains('\r'))
        {
            // Enclose the entire field in double quotes and escape any internal double quotes
            // by doubling them (e.g., " becomes "").
            return $"\"{field.Replace("\"", "\"\"")}\"";
        }

        return field;
    }
}