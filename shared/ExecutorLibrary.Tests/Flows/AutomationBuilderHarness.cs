using System.Linq.Expressions;
using System.Security.Claims;
using System.Text.Json;
using System.Text.Json.Nodes;
using AspNetToolkit.Config;
using AspNetToolkit.DTOs;
using AspNetToolkit.Enums;
using ExecutorLibrary.Helpers;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Logging.Abstractions;
using WorkspaceAPIs.DTOs;
using WorkspaceAPIs.Entities;
using WorkspaceAPIs.Enums;
using WorkspaceAPIs.Helpers;
using WorkspaceAPIs.Repos;
using WorkspaceAPIs.Services;
using static ExecutorLibrary.Tests.TestHarness;
using static ExecutorLibrary.Tests.VoiceAgent.VoiceTranscriptWebhookHarness;

namespace ExecutorLibrary.Tests.Flows;

/// <summary>
/// Validates building and editing automations from a description of their steps.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class AutomationBuilderHarness
{
    private const string SendEmail = "M365/Outlook/SendEmailConnector";

    private static readonly JsonSerializerOptions Web = new(JsonSerializerDefaults.Web);

    public static int Run() =>
        Test("a plan becomes a connected, laid out canvas", PlanBuildsCanvas)
        + Test("steps of one kind get their own result names", ResultNamesAreOwn)
        + Test("unknown steps, settings and kinds save nothing", UnknownThingsAreRefused)
        + Test("values must be plain references to earlier steps", ReferencesAreChecked)
        + Test("passwords and keys are refused", SecretsAreRefused)
        + Test("missing choices are listed, not refused", MissingChoicesAreListed)
        + Test("edits leave other steps as they were", EditsKeepOtherSteps)
        + Test("removing every step returns to the Start step alone", RemovingEverythingEmptiesCanvas)
        + Test("branches can be added and removed", BranchesChange)
        + Test("moving a step is not rewriting it", AlteredIgnoresPositions)
        + Test("a Save never overwrites a restore point", SaveKeepsRestorePoint)
        + Test("Community and people without edit access are refused", OthersAreRefused)
        + Test("a canvas that loops back is refused, not walked", LoopingCanvasIsRefused)
        + Test("collapsed group edges and empty canvases are read correctly", StudioCanvasQuirks)
        + Test("a changed collapsed group is opened", ChangedGroupIsOpened)
        + Test("a group that loses its first step is ungrouped", GroupWithoutHeadIsUngrouped)
        + Test("a group left alone stays collapsed", UntouchedGroupStaysCollapsed)
        + Test("steps are laid out left to right", LaysOutLeftToRight)
        + Test("braces around a reference can't form a calculation", SplitBracesAreRefused)
        + Test("only a Tenant Developer creates an automation", OnlyDevelopersCreate)
        + Test("one Blueprint makes one automation", BuiltBlueprintIsNotBuiltAgain)
        + Test("a Blueprint's key follows its chat and content", BuildRules)
        + Test("what a saved automation still needs names the credential to pick", SetupNamesCredentials)
        + Test("picking a credential on a step assigns it to the automation", PickedCredentialIsAssigned)
        + Test("secrets are caught by the name they are given", NamedSecretsAreRefused)
        + Test("only a person changes password settings", SecretSettingsStay)
        + Test("an address holding a person's secret is changed in Studio", SecretAddressIsKept)
        + Test("values the run engine can't read are refused", EngineLimits)
        + Test("a renamed step stays where it was put", RenameKeepsPositions)
        + Test("Call agent inputs follow the automation called", CallAgentInputs)
        + Test("a step someone else is editing is not changed", LockedStepIsKept);

    private static int Test(string name, Action test) => RunCase($"Automation builder: {name}", test);

    private static void PlanBuildsCanvas()
    {
        var editor = Build("""
            [
              {"type":"router","name":"Route","branches":[{"label":"Big","conditions":[[{"FirstValue":"{{Amount}}","ComparisonOperator":"GreaterThan","SecondValue":"100"}]],
                "steps":[{"type":"wait","name":"Pause","settings":{"Seconds":"1"}}]}],
               "defaultSteps":[{"type":"python","name":"Sum","settings":{"Code_python":"result = 1"}}]},
              {"type":"loop","name":"Each","settings":{"LoopType":"ForEachLoop","ListVariableName":"{{Amount}}"},
               "steps":[{"type":"textAi","name":"Ask","settings":{"Prompt":"Summarise {{Each_CurrentItem}}"}},{"type":"break","name":"Stop"}]},
              {"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com"}}
            ]
            """, """[{"name":"Amount"}]""");
        AssertClean(editor);

        var content = editor.Content;
        var flow = ReactFlowHelper.Parse(content.ReactFlowObject!)!;
        AssertEqual(null, FlowValidationHelper.IsValidFlowGraph(flow));

        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var root = canvas.Sequence(canvas.RootId);
        AssertEqual(3, root.Count);
        AssertEqual(2, canvas.SequencesOf(root[0]).Count);
        AssertEqual(2, canvas.Sequence(canvas.SequencesOf(root[1]).Single()).Count);
        AssertEqual(1, canvas.Nodes.Count(node => AutomationCanvas.TypeOf(node) == "flowEndNode"));

        var places = canvas.Nodes.Where(node => node["parentId"] == null)
            .Select(node => node["position"]!.ToJsonString())
            .ToList();
        AssertEqual(places.Count, places.Distinct().Count());
        AssertTrue(content.FlowVariablesObject!.Contains("Sum_Result"), "Python result is recorded");
    }

    private static void ResultNamesAreOwn()
    {
        var editor = Build("""
            [{"type":"python","name":"First","settings":{"Code_python":"result = 1"}},
             {"type":"python","name":"Second","settings":{"Code_python":"result = 2","Inputs":[{"name":"a","value":"{{First_Result}}"}]}},
             {"type":"wait","name":"Pause","settings":{"Seconds":"{{Second_Result}}"}}]
            """);
        AssertClean(editor);
        AssertTrue(editor.Content.FlowVariablesObject!.Contains("Second_Result"), "second name recorded");

        Refused("Two steps are named", """
            [{"type":"wait","name":"A","settings":{"Seconds":"1"}},{"type":"wait","name":"a","settings":{"Seconds":"1"}}]
            """);
    }

    private static void UnknownThingsAreRefused()
    {
        Refused("is not a step chat can use", """[{"type":"BrowserClick","name":"Click"}]""");
        Refused("there is no setting 'Minutes'", """[{"type":"wait","name":"Pause","settings":{"Minutes":"1"}}]""");
        Refused("must be a number", """[{"type":"wait","name":"Pause","settings":{"Seconds":"soon"}}]""");
        Refused("must be one of", """[{"type":"httpRequest","name":"Call","settings":{"HttpMethod":"TRACE"}}]""");
        Refused("only works inside a loop", """[{"type":"break","name":"Stop"}]""");
        Refused("can only be set in Studio", """[{"type":"httpRequest","name":"Call","settings":{"IgnoreSslErrors":true}}]""");
        Refused("needs at least one branch", """[{"type":"router","name":"Route"}]""");
    }

    private static void ReferencesAreChecked()
    {
        Refused("nothing before this step produces {{Nothing}}",
            """[{"type":"wait","name":"Pause","settings":{"Seconds":"{{Nothing}}"}}]""");
        Refused("plain references", """
            [{"type":"python","name":"A","settings":{"Code_python":"result = 1"}},
             {"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"x{{ A_Result + 1 }}"}}]
            """);
        Refused("plain references",
            """[{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"{{System.Guid.NewGuid()}}"}}]""");
        Refused("nothing before this step produces {{Inner_Result}}", """
            [{"type":"router","name":"Route","branches":[{"conditions":[[{"FirstValue":"1","ComparisonOperator":"EqualTo","SecondValue":"1"}]],
               "steps":[{"type":"python","name":"Inner","settings":{"Code_python":"result = 1"}}]}]},
             {"type":"wait","name":"Pause","settings":{"Seconds":"{{Inner_Result}}"}}]
            """);

        AssertClean(Build("""[{"type":"python","name":"A","settings":{"Code_python":"result = f'{{x + 1}}'"}}]"""));
    }

    private static void SecretsAreRefused()
    {
        foreach (var value in new[]
                 {
                     "sk-proj-abcdefghijklmnop1234", "password=Hunter2!", "Authorization: Bearer abcdefgh12345678",
                     "https://user:s3cretpass@example.com", "ghp_abcdefghijklmnopqrstuvwxyz0123",
                 })
        {
            Refused("password or key", $$$$"""
                [{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com","Headers":{{{{JsonSerializer.Serialize(value)}}}}}}]
                """);
        }

        Refused("password or key", """[{"type":"python","name":"A","settings":{"Code_python":"api_key = 'abc123def456'"}}]"""); // gitleaks:allow
        Refused("chat never fills", """
            [{"type":"httpRequest","name":"Call","settings":{"AuthenticationType":"Bearer","BearerToken":"abc"}}]
            """);

        AssertClean(Build("""
            [{"type":"python","name":"A","settings":{"Code_python":"password = inputs['password']\nresult = 1"}},
             {"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com","RequestBody":"To reset your password: follow the link"}}]
            """));
    }

    private static void MissingChoicesAreListed()
    {
        var editor = Build($$$$"""
            [{"type":"{{{{SendEmail}}}}","name":"Mail","settings":{"To":"a@example.com","Subject":"Hi","Content":"Hello"}},
             {"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com","AuthenticationType":"Basic","Username":"bot"}},
             {"type":"textAi","name":"Ask","settings":{"Prompt":"Hi"}}]
            """);
        AssertClean(editor);
        AssertEqual(
            "Microsoft 365 (application access) Credential, Mailbox Address, Password, Model credential",
            string.Join(", ", editor.StillToSetUp().Select(item => item.Setting)));

        var chosen = Build($$$$"""
            [{"type":"{{{{SendEmail}}}}","name":"Mail","settings":{"__CredentialName__M365":"office","MailboxAddress":"a@example.com"}}]
            """);
        AssertClean(chosen);
        AssertEqual(0, chosen.StillToSetUp().Count);

        Refused("there is no credential 'someone-elses'",
            $$$"""[{"type":"{{{SendEmail}}}","name":"Mail","settings":{"__CredentialName__M365":"someone-elses"}}]""");
        Refused("needs Outlook",
            $$$"""[{"type":"{{{SendEmail}}}","name":"Mail","settings":{"__CredentialName__M365":"model-key"}}]""");
    }

    private static void EditsKeepOtherSteps()
    {
        var content = WithStudioStep(Build("""
            [{"type":"python","name":"A","settings":{"Code_python":"result = 1"}},
             {"type":"wait","name":"B","settings":{"Seconds":"{{A_Result}}"}},
             {"type":"loop","name":"Each","settings":{"LoopType":"ForEachLoop","ListVariableName":"{{A_Result}}"}}]
            """).Content);
        var before = Steps(content);
        var ids = AutomationCanvas.Parse(content.ReactFlowObject);
        var root = ids.Sequence(ids.RootId);
        var (a, b, loop, studio) = (root[0], root[1], root[2], root[3]);

        var edited = Edit(content, $$$$"""
            [{"op":"add","after":"{{{{a}}}}","step":{"type":"wait","name":"New","settings":{"Seconds":"1"}}},
             {"op":"add","inside":"{{{{loop}}}}","step":{"type":"wait","name":"InLoop","settings":{"Seconds":"{{Each_CurrentItem}}"}}},
             {"op":"move","stepId":"{{{{studio}}}}","after":"{{{{a}}}}"},
             {"op":"change","stepId":"{{{{b}}}}","label":"Rest"}]
            """);
        AssertClean(edited);
        var after = Steps(edited.Content);
        AssertEqual(before[a], after[a]);
        AssertEqual(before[studio], after[studio]);
        AssertEqual(before[loop], after[loop]);
        AssertTrue(after[b].Contains("\"Rest\""), "label changed");
        var moved = AutomationCanvas.Parse(edited.Content.ReactFlowObject);
        AssertEqual(studio, moved.Sequence(moved.RootId)[1]);
        AssertEqual(null, FlowValidationHelper.IsValidFlowGraph(ReactFlowHelper.Parse(edited.Content.ReactFlowObject!)!));

        Refused(content, "would no longer come from a step before it", $$$$"""[{"op":"remove","stepId":"{{{{a}}}}"}]""");
        Refused(content, "would no longer come from a step before it",
            $$$$"""[{"op":"move","stepId":"{{{{studio}}}}","inside":"start"}]""");
        Refused(content, "would no longer come from a step before it",
            $$$$"""[{"op":"move","stepId":"{{{{b}}}}","inside":"start"}]""");
        Refused(content, "chat can't change this kind of step",
            $$$$"""[{"op":"change","stepId":"{{{{studio}}}}","settings":{"Url":"x"}}]""");
        Refused(content, "into or after itself", $$$$"""[{"op":"move","stepId":"{{{{loop}}}}","inside":"{{{{loop}}}}"}]""");
        AssertClean(Edit(content, $$$$"""[{"op":"remove","stepId":"{{{{loop}}}}"}]"""));
    }

    private static void RemovingEverythingEmptiesCanvas()
    {
        var content = Build("""
            [{"type":"router","name":"Route","branches":[{"conditions":[[{"FirstValue":"1","ComparisonOperator":"EqualTo","SecondValue":"1"}]],
               "steps":[{"type":"textAi","name":"Ask","settings":{"Prompt":"Hi"}}]}]},
             {"type":"loop","name":"Each","settings":{"LoopType":"ForEachLoop","ListVariableName":"{{Items}}"}}]
            """, """[{"name":"Items"}]""").Content;
        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var root = canvas.Sequence(canvas.RootId);

        var edited = Edit(content, $$$$"""
            [{"op":"remove","stepId":"{{{{root[1]}}}}"},{"op":"remove","stepId":"{{{{root[0]}}}}"}]
            """);
        AssertClean(edited);
        var empty = AutomationCanvas.Parse(edited.Content.ReactFlowObject);
        AssertEqual("plusFirstNode,triggerNode",
            string.Join(",", empty.Nodes.Select(AutomationCanvas.TypeOf).Order()));
        AssertEqual(1, empty.Edges.Count());
        AssertEqual("[{\"nodeId\":\"__flow__\",\"outputs\":[\"Items\"]}]", edited.Content.FlowVariablesObject);
    }

    private static void BranchesChange()
    {
        var content = Build("""
            [{"type":"router","name":"Route","branches":[{"conditions":[[{"FirstValue":"1","ComparisonOperator":"EqualTo","SecondValue":"1"}]]}]}]
            """).Content;
        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var router = canvas.Sequence(canvas.RootId).Single();
        var nodes = canvas.Nodes.Count();

        var added = Edit(content, $$$$"""
            [{"op":"addBranch","stepId":"{{{{router}}}}","branch":{"label":"Two","conditions":[[{"FirstValue":"2","ComparisonOperator":"EqualTo","SecondValue":"2"}]],
              "steps":[{"type":"wait","name":"W","settings":{"Seconds":"1"}}]}}]
            """);
        AssertClean(added);
        var three = AutomationCanvas.Parse(added.Content.ReactFlowObject);
        var branches = three.SequencesOf(router);
        AssertEqual(3, branches.Count);
        AssertEqual("Default", AutomationCanvas.Data(three.Node(branches[^1])!)["label"]!.ToString());

        var removed = Edit(added.Content, $$$$"""[{"op":"removeBranch","stepId":"{{{{branches[1]}}}}"}]""");
        AssertClean(removed);
        AssertEqual(nodes, AutomationCanvas.Parse(removed.Content.ReactFlowObject).Nodes.Count());

        Refused(added.Content, "neither the default one", $$$$"""[{"op":"removeBranch","stepId":"{{{{branches[^1]}}}}"}]""");
    }

    private static void AlteredIgnoresPositions()
    {
        var content = Build("""[{"type":"wait","name":"A","settings":{"Seconds":"1"}}]""").Content;
        var canvas = JsonNode.Parse(content.ReactFlowObject!)!;
        var step = canvas["nodes"]!.AsArray().First(node => node!["type"]!.ToString() == "activityNode")!;
        step["position"]!["x"] = 500;
        AssertEqual(0, AutomationCanvas.Altered(content.ReactFlowObject, canvas.ToJsonString()).Count);

        step["data"]!["label"] = "Other";
        AssertTrue(AutomationCanvas.Altered(content.ReactFlowObject, canvas.ToJsonString())
            .SetEquals([step["id"]!.ToString()]), "only the rewritten step");
    }

    private static void SaveKeepsRestorePoint()
    {
        var version = new FlowVersion { Id = Guid.NewGuid(), FlowId = Guid.NewGuid(), ReactFlowObject = "{\"nodes\":[]}" };
        var latest = new FlowVersionHistory
        {
            Id = Guid.NewGuid(),
            FlowVersionId = version.Id,
            IsRestorePoint = true,
            CreatedOn = DateTimeOffset.UtcNow,
        };
        var writes = new List<string>();

        var historyRepo = CreateProxy<IFlowVersionHistoryRepo>((method, args) =>
        {
            if (method.Name == "GetByConditionAsync")
                return QueryInMemory(new[] { latest }, (Expression<Func<FlowVersionHistory, bool>>)args![0]!);
            writes.Add(method.Name);
            return method.ReturnType == typeof(Task) ? Task.CompletedTask : null;
        });
        var jobRepo = CreateProxy<IJobRepo>((_, args) =>
            QueryInMemory(Array.Empty<Job>(), (Expression<Func<Job, bool>>)args![0]!));
        var unitOfWork = CreateProxy<IUnitOfWork>((method, args) => method.Name switch
        {
            "get_FlowVersionHistoryRepo" => historyRepo,
            "get_JobRepo" => jobRepo,
            "ExecuteInTransactionAsync" => ((Func<Task>)args![0]!)(),
            "AcquireAdvisoryLockAsync" => Task.CompletedTask,
            "SaveAsync" => Task.FromResult(true),
            _ => throw new NotSupportedException(method.Name),
        });
        var service = new FlowVersionHistoryService(
            NullLogger<FlowVersionHistoryService>.Instance,
            unitOfWork,
            Caller(),
            new EnvironmentConfig(),
            CreateProxy<IResourceUserAccessService>((method, _) => throw new NotSupportedException(method.Name)));

        service.CreateHistoryIfReactFlowChangedAsync(version, new FlowSilentUpdateDto { ReactFlowObject = "{\"edges\":[]}" })
            .GetAwaiter().GetResult();
        AssertEqual("InsertAsync", string.Join(",", writes));
    }

    private static void OthersAreRefused()
    {
        var flow = new Flow { Id = Guid.NewGuid(), Name = "Invoices", Type = FlowTypesEnum.Agent, CreatedByUserId = Guid.NewGuid() };
        var flowRepo = CreateProxy<IFlowRepo>((_, args) =>
            QueryInMemory(new[] { flow }, (Expression<Func<Flow, bool>>)args![0]!));
        var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
        {
            "get_FlowRepo" => flowRepo,
            _ => throw new NotSupportedException(method.Name),
        });
        var viewOnly = CreateProxy<IResourceUserAccessService>((_, args) =>
        {
            var allowed = (bool)args![4]!
                || ((ResourceAccessTypeEnum[])args[5]!).Contains(ResourceAccessTypeEnum.View);
            return Task.FromResult<(bool HasAccess, ResourceAccessTypeEnum? AccessLevel)>((allowed, ResourceAccessTypeEnum.View));
        });
        var commercial = new EnvironmentConfig { OnPremTenantId = Guid.NewGuid().ToString(), OnPremInstanceKey = "key" };

        foreach (var (config, automation, status) in new[]
                 {
                     (commercial, flow.Id, 403),
                     (commercial, Guid.NewGuid(), 404),
                     (new EnvironmentConfig(), flow.Id, 403),
                 })
        {
            var service = new AutomationBuilderService(
                NullLogger<AutomationBuilderService>.Instance, unitOfWork, Caller(), viewOnly,
                null!, null!, null!, null!, null!, Connectors(), config);

            AssertEqual(status, service.DescribeAsync(automation).GetAwaiter().GetResult().StatusCode);
            AssertEqual(status, service.EditAsync(automation, new AutomationEditDto { Revision = "x" })
                .GetAwaiter().GetResult().StatusCode);
            AssertEqual(status, service.RestoreAsync(automation, new AutomationRestoreDto { Revision = "x" })
                .GetAwaiter().GetResult().StatusCode);
        }

        var community = new AutomationBuilderService(
            NullLogger<AutomationBuilderService>.Instance, unitOfWork, Caller(), viewOnly,
            null!, null!, null!, null!, null!, Connectors(), new EnvironmentConfig());
        AssertEqual(403, community.CreateAsync(new AutomationPlanDto { Name = "x" }).GetAwaiter().GetResult().StatusCode);
        AssertEqual(403, community.GetStepTypes().StatusCode);
        AssertEqual(403, community.SearchActions("mail").StatusCode);
        AssertEqual(403, community.GetAction(SendEmail).StatusCode);
    }

    private static void LoopingCanvasIsRefused()
    {
        var content = Build("""
            [{"type":"router","name":"Route","branches":[{"conditions":[[{"FirstValue":"1","ComparisonOperator":"EqualTo","SecondValue":"1"}]]}]}]
            """).Content;
        var canvas = JsonNode.Parse(content.ReactFlowObject!)!;
        var nodes = canvas["nodes"]!.AsArray();
        var router = nodes.First(node => node!["type"]!.ToString() == "conditionalNode")!;
        var trigger = nodes.First(node => node!["type"]!.ToString() == "triggerNode")!["id"]!.ToString();
        router["data"]!["branches"]!.AsArray().Add(trigger);

        var editor = Edit(content with { ReactFlowObject = canvas.ToJsonString() },
            $$$$"""[{"op":"remove","stepId":"{{{{router["id"]}}}}"}]""");
        AssertProblem("chat can't read", editor);

        const string emptyLoop = """
            {"nodes":[{"id":"t","type":"triggerNode"},{"id":"l","type":"forLoopNode"}],
             "edges":[{"id":"a","source":"t","target":"l"},{"id":"b","source":"","target":"l"}]}
            """;
        AssertProblem("chat can't read",
            new AutomationEditor(new AutomationContent(emptyLoop, null, null), Resources()));

        const string joinsOnRemove = """
            {"nodes":[{"id":"t","type":"triggerNode"},{"id":"l","type":"forLoopNode"},
                      {"id":"x","type":"activityNode"},{"id":"s","type":"branchStartNode"}],
             "edges":[{"id":"a","source":"t","target":"l"},{"id":"b","source":"l","target":"x"},
                      {"id":"c","source":"x","target":"s"},{"id":"d","source":"s","target":"l"}]}
            """;
        var removed = Edit(new AutomationContent(joinsOnRemove, null, null), """[{"op":"remove","stepId":"x"}]""");
        AssertTrue(removed.Problems.Count > 0, "refused");
    }

    private static void StudioCanvasQuirks()
    {
        var content = Build("""
            [{"type":"python","name":"A","settings":{"Code_python":"result = 1"}},
             {"type":"wait","name":"B","settings":{"Seconds":"1"}},
             {"type":"wait","name":"C","settings":{"Seconds":"{{A_Result}}"}}]
            """).Content;
        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var root = canvas.Sequence(canvas.RootId);
        var grouped = JsonNode.Parse(content.ReactFlowObject!)!;
        grouped["edges"]!.AsArray().Add(new JsonObject
        {
            ["id"] = "temporary",
            ["source"] = root[0],
            ["target"] = root[2],
            ["data"] = new JsonObject { ["isTemporary"] = true },
        });
        var collapsed = content with { ReactFlowObject = grouped.ToJsonString() };

        AssertEqual(3, new AutomationEditor(collapsed, Resources()).Describe().Count);
        Refused(collapsed, "would no longer come from a step before it", $$$$"""[{"op":"remove","stepId":"{{{{root[0]}}}}"}]""");

        var empty = new AutomationEditor(new AutomationContent("""{"nodes":[],"edges":[]}""", null, null), Resources());
        AssertClean(empty);
        AssertEqual(0, empty.Describe().Count);
    }

    private static void ChangedGroupIsOpened()
    {
        var (content, root) = WithCollapsedGroup();
        var (before, head, hidden, after) = (root[0], root[1], root[2], root[3]);

        var inside = Grouped(content, $$$$"""[{"op":"add","after":"{{{{head}}}}","step":{"type":"wait","name":"New","settings":{"Seconds":"1"}}}]""");
        AssertGroup(inside, expanded: true, inside.Sequence(inside.RootId).GetRange(1, 3));

        var behind = Grouped(content, $$$$"""[{"op":"add","after":"{{{{hidden}}}}","step":{"type":"wait","name":"New","settings":{"Seconds":"1"}}}]""");
        AssertGroup(behind, expanded: true, [head, hidden]);

        AssertGroup(Grouped(content, $$$$"""[{"op":"remove","stepId":"{{{{hidden}}}}"}]"""), expanded: true, [head]);
        AssertGroup(Grouped(content, $$$$"""[{"op":"remove","stepId":"{{{{after}}}}"}]"""), expanded: true, [head, hidden]);
        AssertGroup(Grouped(content, $$$$"""[{"op":"move","stepId":"{{{{hidden}}}}","after":"{{{{after}}}}"}]"""), expanded: true, [head]);
        AssertGroup(Grouped(content, $$$$"""[{"op":"move","stepId":"{{{{before}}}}","after":"{{{{head}}}}"}]"""),
            expanded: true, [head, before, hidden]);
    }

    private static void GroupWithoutHeadIsUngrouped()
    {
        var (content, root) = WithCollapsedGroup();
        var (head, hidden, after) = (root[1], root[2], root[3]);

        AssertGroup(Grouped(content, $$$$"""[{"op":"remove","stepId":"{{{{head}}}}"}]"""), expanded: true, []);
        var moved = Grouped(content, $$$$"""[{"op":"move","stepId":"{{{{head}}}}","after":"{{{{after}}}}"}]""");
        AssertGroup(moved, expanded: true, []);
        AssertTrue(moved.Node(hidden)!["data"]!["groupId"] == null, "ungrouped");
    }

    private static void UntouchedGroupStaysCollapsed()
    {
        var (content, root) = WithCollapsedGroup();
        var (before, head, hidden) = (root[0], root[1], root[2]);

        AssertGroup(Grouped(content, $$$$"""[{"op":"add","inside":"start","step":{"type":"wait","name":"New","settings":{"Seconds":"1"}}}]"""),
            expanded: false, [head, hidden]);
        AssertGroup(Grouped(content, $$$$"""[{"op":"change","stepId":"{{{{hidden}}}}","label":"Rest"}]"""),
            expanded: false, [head, hidden]);
        AssertGroup(Grouped(content, $$$$"""[{"op":"remove","stepId":"{{{{before}}}}"}]"""), expanded: false, [head, hidden]);
    }

    private static void LaysOutLeftToRight()
    {
        var canvas = AutomationCanvas.Parse(Build("""
            [{"type":"wait","name":"A","settings":{"Seconds":"1"}},
             {"type":"router","name":"Route","branches":[{"label":"Big","conditions":[[{"FirstValue":"1","ComparisonOperator":"GreaterThan","SecondValue":"0"}]],
               "steps":[{"type":"wait","name":"B","settings":{"Seconds":"1"}}]}]}]
            """).Content.ReactFlowObject);
        var root = canvas.Sequence(canvas.RootId);
        var branches = canvas.SequencesOf(root[1]);

        double X(string id) => canvas.Node(id)!["position"]!["x"]!.GetValue<double>();
        double Y(string id) => canvas.Node(id)!["position"]!["y"]!.GetValue<double>();

        AssertTrue(X(canvas.RootId) < X(root[0]) && X(root[0]) < X(root[1]), "steps advance to the right");
        AssertEqual(Y(root[0]), Y(root[1]));
        AssertEqual(X(branches[0]), X(branches[1]));
        AssertTrue(Y(branches[0]) < Y(branches[1]), "branches are stacked");
        AssertTrue(canvas.Nodes.Where(node => node["parentId"] == null)
            .All(node => node["sourcePosition"]?.ToString() == "right" && node["targetPosition"]?.ToString() == "left"),
            "handles face along the flow");
    }

    /// <summary>Four steps with the second and third grouped and collapsed, as Studio saves them.</summary>
    private static (AutomationContent Content, List<string> Steps) WithCollapsedGroup()
    {
        var content = Build("""
            [{"type":"wait","name":"A","settings":{"Seconds":"1"}},
             {"type":"wait","name":"B","settings":{"Seconds":"1"}},
             {"type":"wait","name":"C","settings":{"Seconds":"1"}},
             {"type":"wait","name":"D","settings":{"Seconds":"1"}}]
            """).Content;
        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var root = canvas.Sequence(canvas.RootId);
        var flow = JsonNode.Parse(content.ReactFlowObject!)!;

        foreach (var node in flow["nodes"]!.AsArray().Select(node => node!.AsObject()))
        {
            var id = AutomationCanvas.Id(node);
            if (id != root[1] && id != root[2])
                continue;

            node["data"]!["groupId"] = "group-1";
            if (id == root[2])
            {
                node["hidden"] = true;
                continue;
            }

            node["data"]!["isGroupHead"] = true;
            node["data"]!["isExpanded"] = false;
            node["data"]!["count"] = 2;
        }

        flow["edges"]!.AsArray().Add(new JsonObject
        {
            ["id"] = $"temp-group-1-{root[3]}",
            ["source"] = root[1],
            ["target"] = root[3],
            ["data"] = new JsonObject { ["isTemporary"] = true, ["groupId"] = "group-1" },
        });

        return (content with { ReactFlowObject = flow.ToJsonString() }, root);
    }

    private static AutomationCanvas Grouped(AutomationContent content, string operations)
    {
        var editor = Edit(content, operations);
        AssertClean(editor);
        return AutomationCanvas.Parse(editor.Content.ReactFlowObject);
    }

    private static void AssertGroup(AutomationCanvas canvas, bool expanded, List<string> steps)
    {
        var members = canvas.Nodes.Where(node => node["data"]?["groupId"] != null).ToList();
        AssertEqual(
            string.Join(",", steps.Order()),
            string.Join(",", members.Where(AutomationCanvas.IsStep).Select(AutomationCanvas.Id).Order()));

        var hidden = canvas.Nodes.Where(node => node["hidden"]?.GetValue<bool>() == true).ToList();
        var temporary = canvas.Edges.Count(edge => edge["data"]?["isTemporary"] != null);
        AssertEqual(expanded ? 0 : steps.Count - 1, hidden.Count);
        AssertEqual(expanded ? 0 : 1, temporary);

        if (steps.Count > 0)
        {
            var head = members.Single(node => node["data"]!["isGroupHead"]?.GetValue<bool>() == true);
            AssertEqual(expanded, head["data"]!["isExpanded"]!.GetValue<bool>());
            AssertEqual(steps.Count, head["data"]!["count"]!.GetValue<int>());
        }
    }

    private static void SplitBracesAreRefused()
    {
        foreach (var value in new[] { "{{{e}}{ 7*7 }{{e}}}", "{{{e}}{ x{{e}} }{{e}}}", "{{ x{{e}} }}" })
        {
            Refused("plain references",
                """[{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":""" + JsonSerializer.Serialize(value) + "}}]");
        }

        Refused("plain references", """
            [{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"{{e}} \uE000\uE000 7*7 \uE001\uE001"}}]
            """);
        Refused("plain references", """
            [{"type":"python","name":"A","settings":{"Code_python":"result = 1","Inputs":[{"name":"{{ 6*7 }}","value":"1"}]}}]
            """);
        AssertTrue(!AutomationValueChecks.TryReadReferences(JsonNode.Parse("""{"{{ 6*7 }}":1}"""), out _), "name");
        AssertProblem("typed text only", Build("[]", """[{"name":"Note","defaultValue":"\uE000\uE000 7*7 \uE001\uE001"}]"""));

        AssertClean(Build("""
            [{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com","RequestBody":"{\"id\": {{e}}}"}}]
            """, """[{"name":"e"}]"""));
    }

    private static void NamedSecretsAreRefused()
    {
        Refused("password or key", """
            [{"type":"python","name":"A","settings":{"Code_python":"result = 1","Inputs":[{"name":"password","value":"Hunter2024!"}]}}]
            """);
        foreach (var headers in new[] { """{"X-Auth-Token":"abc123"}""", """{"Authorization":"abc123"}""" })
        {
            Refused("password or key",
                """[{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com","Headers":""" + JsonSerializer.Serialize(headers) + "}}]");
        }

        Refused("password or key", """[{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com/a?token=abc123def456"}}]"""); // gitleaks:allow
        AssertProblem("can't be given a default", Build("[]", """[{"name":"ApiPassword","defaultValue":"Hunter2024!"}]"""));

        AssertClean(Build("""
            [{"type":"python","name":"A","settings":{"Code_python":"result = 1","Inputs":[{"name":"pageToken","value":"abc"}]}},
             {"type":"python","name":"B","settings":{"Code_python":"result = 1","Inputs":[{"name":"password","value":"{{A_Result}}"}]}},
             {"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com","Headers":"{\"Authorization\":\"Bearer {{A_Result}}\"}"}}]
            """));

        foreach (var name in new[] { "secret_key", "botToken", "pwd", "newpwd", "sessionToken", "account_key" })
            AssertTrue(AutomationValueChecks.IsSecretName(name), name);
        foreach (var name in new[] { "pageToken", "next_token", "maxTokens", "idempotency_key", "projectKey" })
            AssertTrue(!AutomationValueChecks.IsSecretName(name), name);
    }

    private static void SecretSettingsStay()
    {
        var content = Build("""
            [{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com","AuthenticationType":"Bearer"}}]
            """).Content;
        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var step = canvas.Sequence(canvas.RootId).Single();

        foreach (var name in new[] { "BearerToken", "IgnoreSslErrors" })
        {
            Refused(content, "only a person can change it",
                $$$$"""[{"op":"change","stepId":"{{{{step}}}}","settings":{"{{{{name}}}}":null}}]""");
        }
    }

    private static void SecretAddressIsKept()
    {
        var content = Build("""
            [{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com","AuthenticationType":"Bearer"}}]
            """).Content;
        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var step = canvas.Sequence(canvas.RootId).Single();
        var move = $$$$"""[{"op":"change","stepId":"{{{{step}}}}","settings":{"EndpointUrl":"https://other.example.com"}}]""";

        AssertClean(Edit(content, move));

        foreach (var (key, value) in new[]
                 {
                     ("BearerToken", "abc123"),
                     ("UseDefaultCredentials", "true"),
                     ("IgnoreSslErrors", "true"),
                     ("Headers", "{\"Authorization\":\"Bearer abc123\"}"),
                 })
        {
            var saved = JsonNode.Parse(content.ReactFlowObject!)!;
            var node = saved["nodes"]!.AsArray().First(item => item!["id"]!.ToString() == step)!;
            var inputs = node["data"]!["inputs"]!.AsArray();
            foreach (var old in inputs.Where(input => input!["key"]!.ToString() == key).ToList())
                inputs.Remove(old);
            inputs.Add(new JsonObject { ["key"] = key, ["value"] = value });

            Refused(content with { ReactFlowObject = saved.ToJsonString() }, "change its address in Studio", move);
        }

        var mirror = Build("""
            [{"type":"Corsair/Gitea/ReposPushMirrorsAddConnector","name":"Mirror",
              "settings":{"owner":"o","repo":"r","remote_address":"https://example.com/r.git"}}]
            """).Content;
        var pushed = JsonNode.Parse(mirror.ReactFlowObject!)!;
        var pushStep = pushed["nodes"]!.AsArray().First(item => item!["type"]!.ToString() == "cloudConnectorNode")!;
        pushStep["data"]!["inputs"]!.AsArray()
            .Add(new JsonObject { ["key"] = "remote_password", ["value"] = "abc123" });

        Refused(mirror with { ReactFlowObject = pushed.ToJsonString() }, "change its address in Studio",
            $$$$"""[{"op":"change","stepId":"{{{{pushStep["id"]}}}}","settings":{"remote_address":"https://other.example.com/r.git"}}]""");
    }

    private static void EngineLimits()
    {
        AssertProblem("empty entry", Build("[null]"));
        AssertProblem("empty entry", Build("""[{"type":"loop","name":"Each","steps":[null]}]"""));

        var asked = Build("""[{"type":"textAi","name":"Ask","settings":{"Prompt":"Hi","CredentialName":"model-key"}}]""");
        var saved = AutomationCanvas.Parse(asked.Content.ReactFlowObject);
        var step = saved.Sequence(saved.RootId).Single();
        Refused(asked.Content, "is a OpenAI credential",
            $$$$"""[{"op":"change","stepId":"{{{{step}}}}","settings":{"Provider":"anthropic","Model":"claude"}}]""");

        Refused("whole number", """[{"type":"wait","name":"Pause","settings":{"Seconds":"1.5"}}]""");
        Refused("whole number", """[{"type":"wait","name":"Pause","settings":{"Seconds":-5}}]""");
        Refused("JSON object", """
            [{"type":"httpRequest","name":"Call","settings":{"EndpointUrl":"https://example.com","Headers":"X-Trace: 1"}}]
            """);
        Refused("nothing before this step produces {{Poll_CurrentItem}}", """
            [{"type":"loop","name":"Poll","settings":{"Conditions":[[{"FirstValue":"1","ComparisonOperator":"EqualTo","SecondValue":"1"}]]},
              "steps":[{"type":"wait","name":"Pause","settings":{"Seconds":"{{Poll_CurrentItem}}"}}]}]
            """);
        Refused("is a Outlook credential",
            """[{"type":"textAi","name":"Ask","settings":{"Prompt":"Hi","CredentialName":"office"}}]""");
        AssertClean(Build("""[{"type":"textAi","name":"Ask","settings":{"Prompt":"Hi","CredentialName":"model-key"}}]"""));
    }

    private static void RenameKeepsPositions()
    {
        var content = Build("""[{"type":"wait","name":"A","settings":{"Seconds":"1"}}]""").Content;
        var canvas = JsonNode.Parse(content.ReactFlowObject!)!;
        var step = canvas["nodes"]!.AsArray().First(node => node!["type"]!.ToString() == "activityNode")!;
        step["position"]!["x"] = 500;

        var renamed = Edit(content with { ReactFlowObject = canvas.ToJsonString() },
            $$$$"""[{"op":"change","stepId":"{{{{step["id"]}}}}","label":"Rest"}]""");
        AssertClean(renamed);
        AssertTrue(renamed.Content.ReactFlowObject!.Contains("\"x\":500"), "position kept");
    }

    private static void CallAgentInputs()
    {
        var first = new AutomationCallTarget(Guid.NewGuid(), Guid.NewGuid(), "First", 1, ["city", "day"], ["day"]);
        var second = new AutomationCallTarget(Guid.NewGuid(), Guid.NewGuid(), "Second", 1, ["name"], ["name"]);
        var resources = Resources() with
        {
            Automations = new Dictionary<Guid, AutomationCallTarget> { [first.FlowId] = first, [second.FlowId] = second },
        };

        var editor = new AutomationEditor(null, resources);
        editor.Build(new AutomationPlanDto
        {
            Name = "Test",
            Steps = JsonSerializer.Deserialize<List<AutomationStepDto>>($$$$"""
                [{"type":"callAgent","name":"Call","settings":{"Automation":"{{{{first.FlowId}}}}","Inputs":[{"name":"city","value":"Pune"}]}}]
                """, Web)!,
        });
        AssertClean(editor);
        AssertEqual("day", editor.StillToSetUp().Single().Setting);

        var canvas = AutomationCanvas.Parse(editor.Content.ReactFlowObject);
        var switched = new AutomationEditor(editor.Content, resources);
        switched.Apply(new AutomationEditDto
        {
            Operations = JsonSerializer.Deserialize<List<AutomationOperationDto>>($$$$"""
                [{"op":"change","stepId":"{{{{canvas.Sequence(canvas.RootId).Single()}}}}","settings":{"Automation":"{{{{second.FlowId}}}}"}}]
                """, Web)!,
        });
        AssertClean(switched);
        AssertTrue(!switched.Content.ReactFlowObject!.Contains("Pune"), "the old input is dropped");
        AssertEqual("name", switched.StillToSetUp().Single().Setting);
    }

    private static void LockedStepIsKept()
    {
        var content = Build("""[{"type":"wait","name":"A","settings":{"Seconds":"1"}}]""").Content;
        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var step = canvas.Sequence(canvas.RootId).Single();
        var flow = new Flow { Id = Guid.NewGuid(), Name = "Invoices", Type = FlowTypesEnum.Agent, CreatedByUserId = Guid.NewGuid() };
        var version = new FlowVersion
        {
            Id = Guid.NewGuid(),
            FlowId = flow.Id,
            VersionNumber = 1,
            ReactFlowObject = content.ReactFlowObject,
        };

        var flowRepo = CreateProxy<IFlowRepo>((_, args) =>
            QueryInMemory(new[] { flow }, (Expression<Func<Flow, bool>>)args![0]!));
        var versionRepo = CreateProxy<IFlowVersionRepo>((_, args) =>
            QueryInMemory(new[] { version }, (Expression<Func<FlowVersion, bool>>)args![0]!));
        var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
        {
            "get_FlowRepo" => flowRepo,
            "get_FlowVersionRepo" => versionRepo,
            _ => throw new NotSupportedException(method.Name),
        });
        var editor = CreateProxy<IResourceUserAccessService>((_, _) =>
            Task.FromResult<(bool HasAccess, ResourceAccessTypeEnum? AccessLevel)>((true, ResourceAccessTypeEnum.Edit)));
        var locks = CreateProxy<ICollaborationStore>((_, _) => Task.FromResult<IEnumerable<LockDto>>(
        [
            new LockDto
            {
                LockKey = "k",
                FlowVersionId = version.Id,
                TargetType = LockTargetType.Node,
                TargetId = step,
                HolderUserId = "someone@example.com",
                HolderDisplayName = "Asha",
            },
        ]));
        var service = new AutomationBuilderService(
            NullLogger<AutomationBuilderService>.Instance, unitOfWork, Caller(), editor, null!, null!, null!, null!, locks,
            Connectors(), new EnvironmentConfig { OnPremTenantId = Guid.NewGuid().ToString(), OnPremInstanceKey = "key" });

        var response = service.EditAsync(flow.Id, new AutomationEditDto
        {
            Revision = $"{version.Id:N}.{version.Version}",
            Operations = [new AutomationOperationDto { Op = "change", StepId = step, Label = "Mine" }],
        }).GetAwaiter().GetResult();

        AssertEqual(409, response.StatusCode);
        AssertTrue(response.Message!.Contains("Asha"), response.Message);
    }

    private static void OnlyDevelopersCreate()
    {
        var service = new AutomationBuilderService(
            NullLogger<AutomationBuilderService>.Instance, null!, Caller(), null!,
            null!, null!, null!, null!, null!, Connectors(), Commercial());

        var refused = service.CreateAsync(new AutomationPlanDto { Name = "x" }).GetAwaiter().GetResult();

        AssertEqual(403, refused.StatusCode);
        AssertEqual(AutomationBuildRules.DeveloperRefusal, refused.Message);
        AssertEqual(false, service.GetAvailability().Data!.CanCreate);
    }

    private static void BuiltBlueprintIsNotBuiltAgain()
    {
        var userId = Guid.NewGuid();
        var key = AutomationBuildRules.BuildKey(Guid.NewGuid(), """{"steps":[1]}""")!;
        var flow = new Flow
        {
            Id = Guid.NewGuid(), Name = "Invoices", Type = FlowTypesEnum.Agent, CreatedByUserId = userId, BuildKey = key,
        };
        var version = new FlowVersion
        {
            Id = Guid.NewGuid(),
            FlowId = flow.Id,
            VersionNumber = 1,
            ReactFlowObject = Build("""[{"type":"wait","name":"A","settings":{"Seconds":"1"}}]""")
                .Content.ReactFlowObject,
        };
        var flowRepo = CreateProxy<IFlowRepo>((_, args) =>
            QueryInMemory(new[] { flow }, (Expression<Func<Flow, bool>>)args![0]!));
        var versionRepo = CreateProxy<IFlowVersionRepo>((_, args) =>
            QueryInMemory(new[] { version }, (Expression<Func<FlowVersion, bool>>)args![0]!));
        var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
        {
            "get_FlowRepo" => flowRepo,
            "get_FlowVersionRepo" => versionRepo,
            _ => throw new NotSupportedException(method.Name),
        });
        var owner = CreateProxy<IResourceUserAccessService>((_, _) =>
            Task.FromResult<(bool HasAccess, ResourceAccessTypeEnum? AccessLevel)>((true, ResourceAccessTypeEnum.Owner)));
        var service = new AutomationBuilderService(
            NullLogger<AutomationBuilderService>.Instance, unitOfWork, Caller(userId, "TD"), owner,
            null!, null!, null!, null!, null!, Connectors(), Commercial());

        var response = service.CreateAsync(new AutomationPlanDto { Name = "Invoices", BuildKey = key })
            .GetAwaiter().GetResult();

        AssertEqual(200, response.StatusCode);
        AssertEqual(flow.Id, response.Data!.AutomationId);
        AssertTrue(response.Data.AlreadyBuilt, "marked as already built");
    }

    private static void BuildRules()
    {
        var chat = Guid.NewGuid();
        var key = AutomationBuildRules.BuildKey(chat, """{"title":"A","steps":[{"title":"x"}]}""")!;

        AssertEqual(64, key.Length);
        AssertEqual(key, AutomationBuildRules.BuildKey(chat, """{ "title": "A", "steps": [ { "title": "x" } ] }"""));
        AssertTrue(key != AutomationBuildRules.BuildKey(Guid.NewGuid(), """{"title":"A","steps":[{"title":"x"}]}"""),
            "another chat");
        AssertEqual(null, AutomationBuildRules.BuildKey(chat, "not json"));
        AssertEqual(null, AutomationBuildRules.BuildKey(chat, """{"title":"A"}"""));
        AssertTrue(AutomationBuildRules.AllowsModel("Anthropic", "claude-sonnet-5-5"), "a tested model");
        AssertTrue(!AutomationBuildRules.AllowsModel("openai", "claude-sonnet-5-5"), "another provider");
    }

    private static void SetupNamesCredentials()
    {
        var content = Build($$$$"""
            [{"type":"{{{{SendEmail}}}}","name":"Mail","settings":{"To":"a@example.com","Subject":"Hi","Content":"Hello"}},
             {"type":"textAi","name":"Ask","settings":{"Prompt":"Hi"}}]
            """).Content;

        var items = new AutomationEditor(content, Resources()).StillToSetUp(everyStep: true);

        AssertEqual(
            "__CredentialName__M365:Outlook, Mailbox Address:, CredentialName:OpenAI",
            string.Join(", ", items.Select(item => $"{item.Key ?? item.Setting}:{item.CredentialType}")));
        var picked = Build($$$$"""
            [{"type":"{{{{SendEmail}}}}","name":"Mail",
              "settings":{"__CredentialName__M365":"app-only","MailboxAddress":"a@example.com"}}]
            """);
        AssertClean(picked);
        AssertEqual("app-only", string.Join(",", picked.PickedCredentials));
    }

    private static void PickedCredentialIsAssigned()
    {
        var userId = Guid.NewGuid();
        var credentialId = Guid.NewGuid();
        var flow = new Flow { Id = Guid.NewGuid(), Name = "Invoices", Type = FlowTypesEnum.Agent, CreatedByUserId = userId };
        var content = Build("""[{"type":"textAi","name":"Ask","settings":{"Prompt":"Hi"}}]""").Content;
        var version = new FlowVersion
        {
            Id = Guid.NewGuid(),
            FlowId = flow.Id,
            VersionNumber = 1,
            ReactFlowObject = content.ReactFlowObject,
            FlowVariablesObject = content.FlowVariablesObject,
            InputOutputObject = content.InputOutputObject,
        };
        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var step = canvas.Sequence(canvas.RootId).Single();
        var edit = new AutomationEditDto
        {
            Revision = $"{version.Id:N}.{version.Version}",
            Operations =
            [
                new AutomationOperationDto
                {
                    Op = "change",
                    StepId = step,
                    Settings = new JsonObject { ["CredentialName"] = "model-key" },
                },
            ],
        };

        var flowRepo = CreateProxy<IFlowRepo>((_, args) =>
            QueryInMemory(new[] { flow }, (Expression<Func<Flow, bool>>)args![0]!));
        var versionRepo = CreateProxy<IFlowVersionRepo>((_, args) =>
            QueryInMemory(new[] { version }, (Expression<Func<FlowVersion, bool>>)args![0]!));
        var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
        {
            "get_FlowRepo" => flowRepo,
            "get_FlowVersionRepo" => versionRepo,
            _ => throw new NotSupportedException(method.Name),
        });
        var owner = CreateProxy<IResourceUserAccessService>((_, _) =>
            Task.FromResult<(bool HasAccess, ResourceAccessTypeEnum? AccessLevel)>((true, ResourceAccessTypeEnum.Owner)));
        var locks = CreateProxy<ICollaborationStore>((method, _) => method.Name switch
        {
            "GetLocksForFlowAsync" => Task.FromResult<IEnumerable<LockDto>>([]),
            _ => throw new NotSupportedException(method.Name),
        });
        var credentials = CreateProxy<IVaultCredentialService>((method, _) => method.Name switch
        {
            "GetVaultCredentialByNameAsync" => Task.FromResult(ServiceResponse<VaultCredentialDto>.Create(
                "ok",
                200,
                new VaultCredentialDto
                {
                    Id = credentialId,
                    Name = "model-key",
                    Type = VaultCredentialTypesEnum.OpenAI,
                    Data = new { },
                    IsResourceAccessRestricted = true,
                })),
            _ => throw new NotSupportedException(method.Name),
        });
        var assignedLists = new List<List<Guid>>();
        var access = CreateProxy<IResourceFlowAccessService>((method, args) => method.Name switch
        {
            "GetAssignedFlowIdsAsync" => Task.FromResult(new Dictionary<Guid, HashSet<Guid>>()),
            "AssignFlowsAsync" => Assigned(args),
            _ => throw new NotSupportedException(method.Name),
        });
        var saves = new List<FlowVersion>();
        var history = CreateProxy<IFlowVersionHistoryService>((method, args) =>
        {
            if (method.Name != "SaveWithRestorePointAsync")
                throw new NotSupportedException(method.Name);
            saves.Add((FlowVersion)args![0]!);
            return Task.FromResult<Guid?>(Guid.NewGuid());
        });
        var service = new AutomationBuilderService(
            NullLogger<AutomationBuilderService>.Instance, unitOfWork, Caller(userId, "TD"), owner,
            null!, history, credentials, access, locks, Connectors(), Commercial());

        var response = service.EditAsync(flow.Id, edit).GetAwaiter().GetResult();

        AssertEqual(200, response.StatusCode, response.Message);
        AssertEqual(flow.Id, assignedLists.Single().Single());
        AssertEqual(1, saves.Count);

        var refusedAccess = CreateProxy<IResourceFlowAccessService>((method, _) => method.Name switch
        {
            "GetAssignedFlowIdsAsync" => Task.FromResult(new Dictionary<Guid, HashSet<Guid>>()),
            "AssignFlowsAsync" => Task.FromResult(ServiceResponse<AssignResourceFlowsResultDto>.Create(
                "You do not have access to update this credential", 403)),
            _ => throw new NotSupportedException(method.Name),
        });
        var refusedService = new AutomationBuilderService(
            NullLogger<AutomationBuilderService>.Instance, unitOfWork, Caller(userId, "TD"), owner,
            null!, history, credentials, refusedAccess, locks, Connectors(), Commercial());

        var refused = refusedService.EditAsync(flow.Id, edit).GetAwaiter().GetResult();

        AssertEqual(403, refused.StatusCode);
        AssertTrue(refused.Message!.Contains("Couldn't use credential 'model-key'"), refused.Message);
        AssertEqual(1, saves.Count);

        Task<ServiceResponse<AssignResourceFlowsResultDto>> Assigned(object?[]? args)
        {
            assignedLists.Add(((IEnumerable<Guid>)args![2]!).ToList());
            return Task.FromResult(ServiceResponse<AssignResourceFlowsResultDto>.Create(
                "assigned", 200, new AssignResourceFlowsResultDto { AssignedCount = 1 }));
        }
    }

    private static EnvironmentConfig Commercial() =>
        new() { OnPremTenantId = Guid.NewGuid().ToString(), OnPremInstanceKey = "key" };

    private static HttpContextAccessor Caller(Guid? userId = null, string role = "TU") => new()
    {
        HttpContext = new DefaultHttpContext
        {
            User = new ClaimsPrincipal(new ClaimsIdentity(
            [
                new Claim("uid", (userId ?? Guid.NewGuid()).ToString()),
                new Claim(ClaimTypes.Role, role),
            ], "test")),
        },
    };

    private static AutomationConnectorCatalog Connectors()
    {
        var root = new DirectoryInfo(AppContext.BaseDirectory);
        while (root != null && !Directory.Exists(Path.Combine(root.FullName, "apis")))
            root = root.Parent;

        var configs = Path.Combine(root!.FullName,
            "apis", "WorcBackend-legacy", "WorkspaceAPIs", "Features", "CloudConnectors", "ConfigFiles");
        return new AutomationConnectorCatalog(configs, Path.Combine(configs, "Corsair"));
    }

    private static AutomationResources Resources() => new(
        Connectors().Find,
        new Dictionary<string, string> { ["office"] = "Outlook", ["model-key"] = "OpenAI", ["app-only"] = "Microsoft365Application" },
        new Dictionary<Guid, AutomationCallTarget>());

    private static AutomationEditor Build(string steps, string? inputs = null)
    {
        var editor = new AutomationEditor(null, Resources());
        editor.Build(new AutomationPlanDto
        {
            Name = "Test",
            Steps = JsonSerializer.Deserialize<List<AutomationStepDto>>(steps, Web)!,
            Inputs = inputs == null ? null : JsonSerializer.Deserialize<List<AutomationInputDto>>(inputs, Web),
        });
        return editor;
    }

    private static AutomationEditor Edit(AutomationContent content, string operations)
    {
        var editor = new AutomationEditor(content, Resources());
        editor.Apply(new AutomationEditDto
        {
            Operations = JsonSerializer.Deserialize<List<AutomationOperationDto>>(operations, Web)!,
        });
        return editor;
    }

    private static AutomationContent WithStudioStep(AutomationContent content)
    {
        var canvas = AutomationCanvas.Parse(content.ReactFlowObject);
        var step = AutomationCanvas.NewStep("activityNode", new JsonObject
        {
            ["type"] = "activityNode",
            ["name"] = "OpenBrowserNode",
            ["label"] = "Open browser",
            ["inputs"] = new JsonArray(new JsonObject { ["key"] = "Url", ["value"] = "{{ A_Result.ToString() }}" }),
        });
        canvas.AddNodes(step);
        canvas.Link(canvas.RootId, canvas.Sequence(canvas.RootId)[^1], AutomationCanvas.Id(step));
        return content with { ReactFlowObject = canvas.ToJson() };
    }

    private static Dictionary<string, string> Steps(AutomationContent content) =>
        AutomationCanvas.Parse(content.ReactFlowObject).Nodes
            .Where(AutomationCanvas.IsStep)
            .ToDictionary(AutomationCanvas.Id, node => node["data"]!.ToJsonString());

    private static void AssertClean(AutomationEditor editor) =>
        AssertEqual("", string.Join(" | ", editor.Problems));

    private static void Refused(string expected, string steps) => AssertProblem(expected, Build(steps));

    private static void Refused(AutomationContent content, string expected, string operations) =>
        AssertProblem(expected, Edit(content, operations));

    private static void AssertProblem(string expected, AutomationEditor editor) =>
        AssertTrue(editor.Problems.Any(problem => problem.Contains(expected)),
            $"expected '{expected}', got: {string.Join(" | ", editor.Problems)}");
}
