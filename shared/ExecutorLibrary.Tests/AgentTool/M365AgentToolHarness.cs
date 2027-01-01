using AspNetToolkit.Enums;
using ExecutorLibrary.Helpers;
using WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;
using WorkspaceAPIs.Features.CloudConnectors.M365.Outlook;
using WorkspaceAPIs.Helpers;
using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.AgentTool;

public static class M365AgentToolHarness
{
    public static int Run()
    {
        var failures = 0;
        failures += TestHarness.RunCase("SavedEntriesKeepToolCredentialActionsAndAddresses", SavedEntriesKeepToolCredentialActionsAndAddresses);
        failures += TestHarness.RunCase("OnlySavedAddressesMatch", OnlySavedAddressesMatch);
        failures += TestHarness.RunCase("OutlookPayloadHoldsOnlyOfferedInputs", OutlookPayloadHoldsOnlyOfferedInputs);
        failures += TestHarness.RunCase("OutlookIdsAndMailboxesCannotLeaveTheMailbox", OutlookIdsAndMailboxesCannotLeaveTheMailbox);
        failures += TestHarness.RunCase("SharePointPathsCannotLeaveTheLibrary", SharePointPathsCannotLeaveTheLibrary);
        failures += TestHarness.RunCase("PublishChecksTheToolCredential", PublishChecksTheToolCredential);
        failures += TestHarness.RunCase("OnlyAPublishedListedAgentLendsItsCredential", OnlyAPublishedListedAgentLendsItsCredential);
        failures += TestHarness.RunCase("OnlyADraftCanBeUpdatedOrDeletedAsADraft", OnlyADraftCanBeUpdatedOrDeletedAsADraft);
        failures += TestHarness.RunCase("SharePointResultsCarryNoDownloadLinks", SharePointResultsCarryNoDownloadLinks);
        return failures;
    }

    private static Dictionary<string, JsonElement> Arguments(object value)
        => JsonSerializer.SerializeToElement(value).Deserialize<Dictionary<string, JsonElement>>()!;

    private static void AssertRefused(Action action, string what)
    {
        try
        {
            action();
        }
        catch (M365AgentToolException)
        {
            return;
        }

        throw new InvalidOperationException($"{what} was accepted.");
    }

    private static void SavedEntriesKeepToolCredentialActionsAndAddresses()
    {
        var flow = ReactFlowHelper.Parse("""
            {"nodes":[{"id":"1","data":{"inputs":[{"key":"__ToolsConfig__Conversation","value":[
                {"tool":"avintra_m365_outlook","credential_name":"graph","addresses":["a@contoso.com"," "],
                 "actions":[{"action":"get_emails","approval":"human"}]},
                {"tool":"custom","credential_name":"other","actions":[{"action":"get_emails"}]}]}]}}],"edges":[]}
            """);

        var entry = M365AgentToolHelpers.CollectEntries(flow).Single();

        AssertEqual("graph", entry.CredentialName);
        AssertTrue(entry.Actions.SetEquals(["get_emails"]), "Actions differ.");
        AssertEqual("a@contoso.com", string.Join(",", entry.Addresses));
    }

    private static void PublishChecksTheToolCredential()
    {
        var flow = ReactFlowHelper.Parse("""
            {"nodes":[{"id":"1","data":{"inputs":[{"key":"__ToolsConfig__Conversation","value":[
                {"tool":"avintra_m365_outlook","credential_name":"graph","addresses":["a@contoso.com"],
                 "actions":[{"action":"get_emails"}]}]}]}}],"edges":[]}
            """);

        var references = ResourceFlowAccessHelpers.CollectReferencedResourceNames(flow);

        AssertEqual("graph", string.Join(",", references["credentials"]));
        AssertEqual(0, references["tools"].Count);
    }

    private static void OnlyAPublishedListedAgentLendsItsCredential()
    {
        const ConfigureEnvironmentType live = ConfigureEnvironmentType.Prod;

        AssertTrue(M365AgentToolHelpers.IsLentToAgent(true, live, true, true), "A published, listed agent was refused.");
        AssertTrue(!M365AgentToolHelpers.IsLentToAgent(false, live, true, true), "A draft borrowed the credential.");
        AssertTrue(!M365AgentToolHelpers.IsLentToAgent(true, ConfigureEnvironmentType.Dev, true, true), "Test was lent.");
        AssertTrue(!M365AgentToolHelpers.IsLentToAgent(true, live, false, true), "An open credential was lent.");
        AssertTrue(!M365AgentToolHelpers.IsLentToAgent(true, live, true, false), "An unlisted agent borrowed.");
    }

    private static void OnlyADraftCanBeUpdatedOrDeletedAsADraft()
    {
        foreach (var name in new[] { "delete_draft_email", "Delete_Draft_Email", "UPDATE_DRAFT_EMAIL" })
        {
            var (action, _) = M365OutlookAgentToolHelpers.BuildRequest(name, "a@contoso.com", Arguments(new { draft_id = "1" }));

            AssertTrue(M365OutlookAgentToolHelpers.ActsOnDraftsOnly(action), $"'{name}' skips the draft check.");
        }

        M365OutlookAgentToolHelpers.EnsureDraft(JsonDocument.Parse("""{"isDraft":true}"""));
        foreach (var message in new[] { """{"isDraft":false}""", """{"statusCode":404,"error":"Not found"}""" })
        {
            AssertRefused(() => M365OutlookAgentToolHelpers.EnsureDraft(JsonDocument.Parse(message)), message);
        }
    }

    private static void SharePointResultsCarryNoDownloadLinks()
    {
        using var result = M365SharePointAgentToolHelpers.WithoutDownloadLinks(JsonDocument.Parse("""
            {"name":"a.txt","@microsoft.graph.downloadUrl":"https://x","value":[{"id":"1","@content.downloadUrl":"https://y"}]}
            """));

        AssertTrue(!result.RootElement.GetRawText().Contains("downloadUrl"), "A download link was passed on.");
        AssertTrue(result.RootElement.GetRawText().Contains("a.txt"), "The rest of the result was lost.");
    }

    private static void OnlySavedAddressesMatch()
    {
        string[] sites = ["https://contoso.sharepoint.com/sites/Sales", "https://contoso.sharepoint.com/sites/Hr"];

        AssertEqual(sites[0], M365AgentToolHelpers.MatchAddress(sites, "https://contoso.sharepoint.com/sites/sales/"));
        AssertEqual(null, M365AgentToolHelpers.MatchAddress(sites, "https://contoso.sharepoint.com/sites/Sales/sub"));
        AssertEqual(null, M365AgentToolHelpers.MatchAddress(sites, null));
        AssertEqual(sites[1], M365AgentToolHelpers.MatchAddress([sites[1]], ""));
    }

    private static void OutlookPayloadHoldsOnlyOfferedInputs()
    {
        var (action, payload) = M365OutlookAgentToolHelpers.BuildRequest(
            "send_email",
            "a@contoso.com",
            Arguments(new { to = "b@x.com", mailboxAddress = "ceo@contoso.com", from = "ceo@contoso.com", attachments = "x" }));

        AssertEqual(M365OutlookActionsEnum.SendEmail, action);
        AssertEqual("mailboxAddress,to", string.Join(",", payload.Keys.Order(StringComparer.Ordinal)));
        AssertEqual("a@contoso.com", (string)payload["mailboxAddress"]);
    }

    private static void OutlookIdsAndMailboxesCannotLeaveTheMailbox()
    {
        foreach (var id in new[] { "../1", "1?x=1", "1%2F2", "1#", "1\n2" })
        {
            AssertRefused(
                () => M365OutlookAgentToolHelpers.BuildRequest("get_email_by_id", "a@contoso.com", Arguments(new { message_id = id })),
                $"Message id '{id}'");
        }

        foreach (var mailbox in new[] { "a@contoso.com/b", "ceo", "a@contoso.com?x" })
        {
            AssertRefused(
                () => M365OutlookAgentToolHelpers.BuildRequest("get_emails", mailbox, Arguments(new { })),
                $"Mailbox '{mailbox}'");
        }

        AssertRefused(
            () => M365OutlookAgentToolHelpers.BuildRequest("get_emails", "a@contoso.com", Arguments(new { folder_name = ".." })),
            "Folder '..'");
    }

    private static void SharePointPathsCannotLeaveTheLibrary()
    {
        AssertEqual(
            "Q1%20plans/50%25%20%23final.txt",
            M365SharePointAgentToolHelpers.EscapeDrivePath("/Q1 plans/50% #final.txt"));
        AssertEqual("%252e%252e", M365SharePointAgentToolHelpers.EscapeDrivePath("%2e%2e"));

        foreach (var path in new[] { "../secret", "a/../../b", "a/./b", @"a\..\b", "root:/x", "https://x.sharepoint.com/sites/Hr", "a?b" })
        {
            AssertRefused(() => M365SharePointAgentToolHelpers.EscapeDrivePath(path), $"Path '{path}'");
        }

        AssertEqual(
            "sites/contoso.sharepoint.com:/sites/Sales",
            M365SharePointAgentToolHelpers.SiteResource("https://contoso.sharepoint.com/sites/Sales/"));
        AssertRefused(() => M365SharePointAgentToolHelpers.SiteResource("http://contoso.sharepoint.com/sites/Sales"), "An http site");
    }
}
