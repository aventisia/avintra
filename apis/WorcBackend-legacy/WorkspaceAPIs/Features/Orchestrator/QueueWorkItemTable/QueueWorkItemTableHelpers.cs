using Newtonsoft.Json.Linq;

namespace WorkspaceAPIs.Helpers;

public static class QueueWorkItemTableHelpers
{
    /// <summary>
    /// Overlays the incoming work item data on the stored data: incoming keys replace stored ones, including explicit nulls, and keys absent from the incoming data keep their stored value.
    /// </summary>
    public static JObject MergeWorkItemData(string? existingPayload, JObject incomingData)
    {
        var merged = TryParseObject(existingPayload) ?? new JObject();
        merged.Merge(incomingData, new JsonMergeSettings
        {
            MergeArrayHandling = MergeArrayHandling.Replace,
            MergeNullValueHandling = MergeNullValueHandling.Merge
        });
        return merged;
    }

    private static JObject? TryParseObject(string? payload)
    {
        if (string.IsNullOrWhiteSpace(payload))
            return null;

        try
        {
            return JToken.Parse(payload) as JObject;
        }
        catch (Newtonsoft.Json.JsonReaderException)
        {
            return null;
        }
    }
}
