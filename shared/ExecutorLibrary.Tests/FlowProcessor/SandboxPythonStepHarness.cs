using ExecutorLibrary.FlowProcessor;
using ExecutorLibrary.FlowProcessor.Interfaces;
using ExecutorLibrary.FlowProcessor.Models;
using ExecutorLibrary.Models;
using NodeLibrary.Enums;
using NodeLibrary.Models;
using NodeLibrary.Core;
using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.FlowProcessor;

internal static class SandboxPythonStepHarness
{
    private const string HostileText = "He said \"hi\"\n'); import os #\n{{secret}} {x} \\";
    private const string BracesCode = "print(f\"{{secret}}\")\nresult = {\"a\": {\"b\": 1}}";

    internal static int Run()
    {
        var failures = 0;
        failures += RunCase("SandboxPython_InputsKeepTheirTextAndType", InputsKeepTheirTextAndType);
        failures += RunCase("SandboxPython_TablesAndNonEnglishTextReachTheScript", TablesAndNonEnglishTextReachTheScript);
        failures += RunCase("SandboxPython_InputLogMasksSecretsByName", InputLogMasksSecretsByName);
        failures += RunCase("SandboxPython_LaterStepsReadResultFields", LaterStepsReadResultFields);
        failures += RunCase("SandboxPython_LoopPassesTheCurrentItem", LoopPassesTheCurrentItem);
        failures += RunCase("SandboxPython_FailuresSayWhy", FailuresSayWhy);
        failures += RunCase("SandboxPython_WarningsStillSucceed", WarningsStillSucceed);
        failures += RunCase("SandboxPython_LogCutsPrintedTextAtTenThousandCharacters", LogCutsPrintedText);
        failures += RunCase("SandboxPython_WithoutARunnerNothingRuns", WithoutARunnerNothingRuns);
        return failures;
    }

    private static void InputsKeepTheirTextAndType()
    {
        var calls = new List<(string Code, string Inputs, int Timeout)>();
        var step = PythonStep(
            BracesCode,
            """[{"name":"mail","value":"{{Mail.subject}}"},{"name":"count","value":"{{Mail.total}}"},{"name":"rows","value":"{{Mail.rows}}"},{"name":"label","value":"to {{Mail.to}}"}]""",
            timeout: 999);

        Execute(step, new CodeRunResult(null, ExitCode: 0), calls, new()
        {
            ["secret"] = "hidden",
            ["Mail"] = JsonSerializer.SerializeToElement(new { subject = HostileText, total = 3, rows = new[] { new { n = 1 } }, to = "Jane" }),
        });

        var call = calls.Single();
        var inputs = JsonNode.Parse(call.Inputs)!;
        AssertEqual(BracesCode, call.Code);
        AssertEqual(HostileText, inputs["mail"]!.GetValue<string>());
        AssertEqual(3, inputs["count"]!.GetValue<int>());
        AssertEqual(1, inputs["rows"]![0]!["n"]!.GetValue<int>());
        AssertEqual("to Jane", inputs["label"]!.GetValue<string>());
        AssertEqual(120, call.Timeout);
    }

    private static void TablesAndNonEnglishTextReachTheScript()
    {
        var calls = new List<(string Code, string Inputs, int Timeout)>();
        var table = new System.Data.DataTable();
        table.Columns.Add("city", typeof(string));
        table.Columns.Add("note", typeof(string));
        table.Rows.Add("Pune", DBNull.Value);
        var text = new string('\u4E2D', 300_000);
        var step = PythonStep("result = 1", """[{"name":"table","value":"{{Table}}"},{"name":"row","value":"{{Row}}"},{"name":"rows","value":"{{Table.Rows}}"},{"name":"text","value":"{{Text}}"}]""");

        var result = Execute(step, new CodeRunResult(null, ExitCode: 0), calls, new() { ["Table"] = table, ["Row"] = table.Rows[0], ["Text"] = text });

        AssertEqual(FlowExecutionStatus.Completed, result.Status, result.ErrorMessage);
        var inputs = JsonNode.Parse(calls.Single().Inputs)!;
        AssertEqual("Pune", inputs["table"]![0]!["city"]!.GetValue<string>());
        AssertEqual("Pune", inputs["row"]!["city"]!.GetValue<string>());
        AssertEqual("Pune", inputs["rows"]![0]!["city"]!.GetValue<string>());
        AssertTrue(inputs["row"]!["note"] is null, "a blank cell should be empty");
        AssertEqual(text, inputs["text"]!.GetValue<string>());
        AssertTrue(System.Text.Encoding.UTF8.GetByteCount(calls.Single().Inputs) < 1024 * 1024, "900 KB of text must stay under 1 MB");
    }

    private static void InputLogMasksSecretsByName()
    {
        var step = PythonStep("result = 1", """[{"name":"password","value":"hunter2"},{"name":"city","value":"Pune"}]""");

        var result = Execute(step, new CodeRunResult(null, ExitCode: 0), []);

        var logged = result.NodeLogs.Single(log => log.NodeId == "python").Inputs["Inputs"];
        AssertTrue(logged.Contains("Pune") && !logged.Contains("hunter2"), logged);
    }

    private static void LaterStepsReadResultFields()
    {
        var calls = new List<(string Code, string Inputs, int Timeout)>();
        var first = PythonStep("result = {'total': 7}", "[]", id: "first");
        var second = PythonStep("result = inputs['total']", """[{"name":"total","value":"{{Result.total}}"}]""", id: "second");

        var result = Execute([first, second], new CodeRunResult(null, ExitCode: 0, ResultJson: """{"total":7}"""), calls);

        AssertEqual(FlowExecutionStatus.Completed, result.Status, result.ErrorMessage);
        AssertEqual(7, JsonNode.Parse(calls[1].Inputs)!["total"]!.GetValue<int>());
    }

    private static void LoopPassesTheCurrentItem()
    {
        var calls = new List<(string Code, string Inputs, int Timeout)>();
        var body = PythonStep("result = inputs['item']", """[{"name":"item","value":"{{CurrentItem}}"}]""", id: "work");
        var loop = Node("loop", "forLoopNode", "Loop",
            Input("LoopType", "ForEachLoop"), Input("ListVariableName", "{{items}}"));
        loop.Data.MergeBranchesNodeId = "merge";
        loop.Data.Outputs = [Output("ItemVariableName", "CurrentItem")];
        var branchEnd = Node("branch-end", "branchEndNode", "branchEndNode");
        branchEnd.Data.CustomParentId = "loop";
        var flow = new ReactFlowDataModel
        {
            Nodes =
            [
                Node("start", "triggerNode", "manualTrigger"), loop, Node("branch-start", "branchStartNode", "branchStartNode"),
                body, branchEnd, Node("merge", "mergeBranchesNode", "mergeBranchesNode"), Node("end", "flowEndNode", "flowEndNode"),
            ],
            Edges =
            [
                Edge("start", "loop"), Edge("loop", "branch-start"), Edge("branch-start", "work"), Edge("work", "branch-end"),
                Edge("branch-end", "merge", handle: "branch-return"), Edge("merge", "loop", "loopBack", "branch-return"), Edge("merge", "end"),
            ],
        };

        var result = Execute(flow, new CodeRunResult(null, ExitCode: 0), calls, new() { ["items"] = new[] { 4, 5, 6 } });

        AssertEqual(FlowExecutionStatus.Completed, result.Status, result.ErrorMessage);
        AssertEqual("4,5,6", string.Join(",", calls.Select(call => JsonNode.Parse(call.Inputs)!["item"]!.ToString())));
    }

    private static void FailuresSayWhy()
    {
        var cases = new (CodeRunResult Run, string Expected)[]
        {
            (new CodeRunResult(null, ExitCode: 1, ScriptError: "Line 2: ZeroDivisionError: division by zero\0"), "Line 2: ZeroDivisionError"),
            (new CodeRunResult(null, TimedOut: true), "time limit of 60 seconds"),
            (new CodeRunResult(null, OutputLimitHit: true), "64 KB"),
            (new CodeRunResult("The Result is over the 256 KB limit."), "256 KB"),
            (new CodeRunResult(null, Stdout: new string('a', 40_000), Stderr: new string('b', 40_000), ExitCode: 0), "64 KB"),
        };

        foreach (var (run, expected) in cases)
        {
            var result = Execute(PythonStep("result = 1", "[]"), run, []);
            AssertEqual(FlowExecutionStatus.Failed, result.Status, expected);
            var status = result.NodeLogs.Single(log => log.NodeId == "python").Outputs["Status"];
            AssertTrue(status.Contains(expected), $"expected '{expected}' in '{status}'");
            AssertTrue(!status.Contains('\0'), "a NUL reached the status");
        }
    }

    private static void WarningsStillSucceed()
    {
        var run = new CodeRunResult(null, Stdout: "done\n", Stderr: "UserWarning: careful\n", ExitCode: 0);
        var result = Execute(PythonStep("result = 1", "[]"), run, []);

        AssertEqual(FlowExecutionStatus.Completed, result.Status, result.ErrorMessage);
        var printed = result.NodeLogs.Single(log => log.NodeId == "python").Outputs["PrintedText"];
        AssertTrue(printed.Contains("done") && printed.Contains("UserWarning"), printed);
    }

    private static void LogCutsPrintedText()
    {
        var run = new CodeRunResult(null, Stdout: "[\"" + new string('a', 20_000) + "\"]", ExitCode: 0);
        var result = Execute(PythonStep("result = 1", "[]"), run, []);

        var printed = result.NodeLogs.Single(log => log.NodeId == "python").Outputs["PrintedText"];
        AssertTrue(printed.Length is >= 10_000 and < 10_100, $"logged {printed.Length} characters");
    }

    private static void WithoutARunnerNothingRuns()
    {
        var result = Execute(Flow(PythonStep("result = 1", "[]")), null, [], null);

        AssertEqual(FlowExecutionStatus.Failed, result.Status);
        var status = result.NodeLogs.Single(log => log.NodeId == "python").Outputs["Status"];
        AssertTrue(status.Contains("Avintra servers"), status);
    }

    private static FlowExecutionResult Execute(
        ReactFlowNodeModel step,
        CodeRunResult run,
        List<(string Code, string Inputs, int Timeout)> calls,
        Dictionary<string, object?>? variables = null)
        => Execute(Flow(step), run, calls, variables);

    private static FlowExecutionResult Execute(
        ReactFlowNodeModel[] steps,
        CodeRunResult run,
        List<(string Code, string Inputs, int Timeout)> calls)
        => Execute(Flow(steps), run, calls, null);

    private static FlowExecutionResult Execute(
        ReactFlowDataModel flow,
        CodeRunResult? run,
        List<(string Code, string Inputs, int Timeout)> calls,
        Dictionary<string, object?>? variables)
    {
        var caller = new CallerContext { UserId = Guid.NewGuid() };
        if (run is not null)
        {
            caller.SetCodeRunner((code, inputs, timeout) =>
            {
                calls.Add((code, inputs, timeout));
                return Task.FromResult(run);
            });
        }

        var initial = variables ?? [];
        initial["_caller"] = caller;
        return new ExecutorLibrary.FlowProcessor.FlowProcessor(new NodeProcessor(), new NoSubFlows())
            .ExecuteAsync(flow, initial)
            .GetAwaiter()
            .GetResult();
    }

    private static ReactFlowDataModel Flow(params ReactFlowNodeModel[] steps)
    {
        ReactFlowNodeModel[] nodes =
            [Node("start", "triggerNode", "manualTrigger"), .. steps, Node("end", "flowEndNode", "flowEndNode")];
        return new ReactFlowDataModel
        {
            Nodes = [.. nodes],
            Edges = nodes.Zip(nodes.Skip(1), (from, to) => Edge(from.Id, to.Id)).ToList(),
        };
    }

    private static ReactFlowNodeModel PythonStep(string code, string inputs, int timeout = 60, string id = "python")
        => Node(id, "activityNode", "RunSandboxPythonNode",
            Input("Code_python", JsonSerializer.SerializeToElement(code)),
            Input("Inputs", JsonDocument.Parse(inputs).RootElement),
            Input("TimeoutSeconds", JsonSerializer.SerializeToElement(timeout)));

    private static ReactFlowNodeModel Node(string id, string type, string name, params ReactFlowNodeInput[] inputs)
        => new() { Id = id, Type = type, Data = new ReactFlowNodeData { Name = name, Label = name, Inputs = [.. inputs] } };

    private static ReactFlowNodeInput Input(string key, object value) => new() { Key = key, Value = value };

    private static ReactFlowNodeOutput Output(string key, string alias)
        => new() { Key = key, Value = new ReactFlowNodeOutputValue { Value = alias, Enabled = true } };

    private static ReactFlowEdgeModel Edge(string source, string target, string? type = null, string? handle = null)
        => new() { Id = $"{source}->{target}", Source = source, Target = target, Type = type, SourceHandle = handle };

    private sealed class NoSubFlows : IFlowGraphProvider
    {
        public Task<ReactFlowDataModel?> GetFlowGraphAsync(Guid flowVersionId, CancellationToken cancellationToken = default)
            => Task.FromResult<ReactFlowDataModel?>(null);
    }
}
