using System.Text.Json;
using ExecutorLibrary.FlowProcessor;
using ExecutorLibrary.FlowProcessor.Interfaces;
using ExecutorLibrary.FlowProcessor.Models;
using ExecutorLibrary.Models;
using NodeLibrary.Enums;
using NodeLibrary.Models;

namespace ExecutorLibrary.Tests.FlowProcessor;

public static class FlowProcessorMatrixTestHarness
{
    public static int Run()
    {
        var failures = 0;
        failures += RunCase("OuterLoopCallsBlockWithInnerLoop", BuildOuterLoopWithInnerLoop, AssertOuterLoopWithInnerLoop);
        failures += RunCase("BlockContainsRouterBranch", BuildBlockWithRouter, AssertBlockWithRouter);
        failures += RunCase("NestedBlockCalls", BuildNestedBlocks, AssertNestedBlocks);
        failures += RunCase("BreakExitsLoopEarly", BuildBreakLoopFlow, AssertBreakLoopFlow);
        failures += RunCase("ContinueSkipsToNextIteration", BuildContinueLoopFlow, AssertContinueLoopFlow);
        failures += RunCase("BreakOutsideLoopFailsValidation", BuildBreakOutsideLoopFlow, AssertBreakOutsideLoopFails, FlowExecutionStatus.Failed);
        failures += RunCase("ConditionalContinueSkipsMatchingIterations", BuildConditionalContinueFlow, AssertConditionalContinueFlow);
        failures += RunCase("ConditionalContinueFallsThroughWhenFalse", BuildAlwaysFalseContinueFlow, AssertAlwaysFalseContinueFlow);
        failures += RunCase("ConditionalBreakExitsOnMatchingIteration", BuildConditionalBreakFlow, AssertConditionalBreakFlow);
        failures += RunCase("ConditionalBreakFallsThroughWhenFalse", BuildAlwaysFalseBreakFlow, AssertAlwaysFalseBreakFlow);
        failures += RunCase("ContinueInsideRouterRepeatsEveryIteration", BuildContinueInsideRouterFlow, AssertContinueInsideRouterFlow);
        failures += RunCase("BreakInsideNestedLoopExitsInnerOnly", () => BuildNestedLoopWithFlowControl("nested-break", "breakLoopNode"), AssertNestedBreakExitsInnerOnly);
        failures += RunCase("ContinueInsideNestedLoopSkipsInnerOnly", () => BuildNestedLoopWithFlowControl("nested-continue", "continueLoopNode"), AssertNestedContinueSkipsInnerOnly);

        failures += RunCase(
            "FailedSubFlowMarksCallerFailed",
            BuildBrokenSubFlow,
            AssertCallerFlipped,
            FlowExecutionStatus.Failed);

        failures += RunCase(
            "FailedSubFlowKeepsInnerStatus",
            BuildSubFlowWithFailingNode,
            AssertCallerKeepsInnerStatus,
            FlowExecutionStatus.Failed,
            new FailingNodeProcessor("broken-work"));

        failures += RunCase(
            "FailedNestedSubFlowDoesNotDoublePrefix",
            BuildNestedBlocksWithMissingInner,
            AssertNestedFailurePrefix,
            FlowExecutionStatus.Failed);

        var abortCts = new CancellationTokenSource();
        failures += RunCase(
            "AbortMarksInFlightNode",
            BuildSimpleFlow,
            AssertAbortMarker,
            FlowExecutionStatus.Aborted,
            new CancellingNodeProcessor(abortCts, "work"),
            abortCts.Token);

        var abortCallerCts = new CancellationTokenSource();
        failures += RunCase(
            "AbortMarksOpenSubFlowCaller",
            BuildBlockCallingCancelFlow,
            AssertAbortMarksCaller,
            FlowExecutionStatus.Aborted,
            new CancellingNodeProcessor(abortCallerCts, "work"),
            abortCallerCts.Token);

        var abortLoadCts = new CancellationTokenSource();
        var abortLoadScenario = BuildBlockCallingCancelFlow();
        failures += RunCase(
            "AbortDuringSubFlowLoadMarksCallerOnce",
            () => abortLoadScenario,
            AssertAbortMarksCaller,
            FlowExecutionStatus.Aborted,
            null,
            abortLoadCts.Token,
            new CancellingOnLoadFlowProvider(abortLoadScenario.SubFlows, abortLoadCts));

        failures += RunCase("CallAgentInLoopCarriesLoopContext", BuildOuterLoopCallingAgent, AssertCallAgentLoopContext);

        failures += RunCase(
            "RepeatedCallAgentSeesOnlyOwnInputs",
            BuildRepeatedCallAgent,
            AssertRepeatedCallAgent,
            nodeProcessor: new CaptureNodeProcessor("greeting", "firstOnly"),
            initialVariables: new Dictionary<string, object?> { ["greeting"] = "parent" });

        failures += RunCase(
            "LoopCallAgentIterationsSeeOnlyOwnInputs",
            BuildLoopCallAgentWithBranchingInputs,
            AssertLoopCallAgentWithBranchingInputs,
            nodeProcessor: new CaptureNodeProcessor("picked", "firstOnly"),
            initialVariables: new Dictionary<string, object?> { ["items"] = new[] { 1, 2 } });

        failures += RunCase(
            "NestedCallAgentsRestoreParentInputs",
            BuildNestedCallAgentInputs,
            AssertNestedCallAgentInputs,
            nodeProcessor: new CaptureNodeProcessor("tag", "outerOnly", "innerOnly"),
            initialVariables: new Dictionary<string, object?> { ["tag"] = "parent" });

        failures += RunCase(
            "CallAgentOutputsPersistWhileSeededNamesRestore",
            BuildCallAgentWritingOutputs,
            AssertCallAgentWritingOutputs,
            nodeProcessor: new CaptureNodeProcessor("greeting", "firstOnly")
            {
                OutputValues = new Dictionary<string, object?>
                {
                    ["summary"] = "from-subflow",
                    ["greeting"] = "node-write",
                    ["firstOnly"] = "node-write"
                }
            },
            initialVariables: new Dictionary<string, object?> { ["greeting"] = "parent" });

        return failures;
    }

    private static int RunCase(
        string name,
        Func<(ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows)> build,
        Action<FlowExecutionResult> assert,
        FlowExecutionStatus expectedStatus = FlowExecutionStatus.Completed,
        INodeProcessor? nodeProcessor = null,
        CancellationToken cancellationToken = default,
        IFlowGraphProvider? providerOverride = null,
        Dictionary<string, object?>? initialVariables = null)
    {
        try
        {
            var scenario = build();
            var provider = providerOverride ?? new DictionaryFlowProvider(scenario.SubFlows);
            var processor = new ExecutorLibrary.FlowProcessor.FlowProcessor(nodeProcessor ?? new RecordingNodeProcessor(), provider);
            var result = processor.ExecuteAsync(
                scenario.Main,
                initialVariables ?? new Dictionary<string, object?> { ["items"] = new[] { 1, 2, 3 } },
                cancellationToken)
                .GetAwaiter()
                .GetResult();

            if (result.Status != expectedStatus)
                throw new InvalidOperationException($"Expected status {expectedStatus}, got {result.Status}: {result.ErrorMessage}");

            assert(result);
            Console.WriteLine($"  PASS: {name}");
            return 0;
        }
        catch (Exception ex)
        {
            Console.WriteLine($"  FAIL: {name}");
            Console.WriteLine($"        {ex.Message}");
            return 1;
        }
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildOuterLoopWithInnerLoop()
    {
        var blockVersion = Guid.NewGuid();
        var main = CreateLinearLoopFlow("main-loop", "items", "call-block", blockVersion);
        var block = CreateLinearLoopFlow("block-loop", "items", "block-work", null);
        return (main, new Dictionary<Guid, ReactFlowDataModel> { [blockVersion] = block });
    }

    private static void AssertOuterLoopWithInnerLoop(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        var callerLogs = logs.Where(log => log.NodeId == "call-block").ToList();
        AssertEqual(3, callerLogs.Count, "outer loop should invoke the block three times");
        AssertTrue(callerLogs.SequenceEqual(callerLogs.OrderBy(log => log.ExecutedAt)), "caller entries must remain in execution order");
        AssertEqual(0, callerLogs[0].LoopIterationIndex, "first block iteration");
        AssertEqual(1, callerLogs[1].LoopIterationIndex, "second block iteration");
        AssertEqual(2, callerLogs[2].LoopIterationIndex, "third block iteration");

        foreach (var callerLog in callerLogs)
        {
            var firstInternalLog = logs.First(log => log.CallerReferenceId == "call-block" && log.ExecutedAt >= callerLog.ExecutedAt);
            AssertTrue(firstInternalLog.ExecutedAt >= callerLog.ExecutedAt, "caller must precede internal logs");
            AssertEqual(callerLog.LoopIterationIndex, firstInternalLog.LoopIterationIndex, "inner log must retain outer loop iteration");
        }

        var innerLoopLogs = logs.Where(log => log.NodeId == "block-loop-loop").ToList();
        AssertEqual(12, innerLoopLogs.Count, "inner loop should log enter, continue, and exit for each block invocation");
        AssertTrue(innerLoopLogs.All(log => log.CallerReferenceId == "call-block"), "inner loop logs must retain the block caller");
        AssertTrue(innerLoopLogs.All(log => log.LoopReferenceId == "block-loop-loop"), "inner loop owns its loop reference");
        AssertTrue(innerLoopLogs.All(log => log.LoopIterationIndex >= 0), "inner loop logs must have an iteration index");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildBlockWithRouter()
    {
        var blockVersion = Guid.NewGuid();
        var main = CreateMainBlockFlow("call-router-block", blockVersion);
        var block = CreateRouterFlow("router-block");
        return (main, new Dictionary<Guid, ReactFlowDataModel> { [blockVersion] = block });
    }

    private static void AssertBlockWithRouter(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        foreach (var nodeId in new[] { "router", "default-branch", "router-work", "router-branch-end", "router-merge" })
        {
            var log = logs.Single(item => item.NodeId == nodeId);
            AssertEqual("call-router-block", log.CallerReferenceId, $"{nodeId} caller reference");
        }
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildNestedBlocks()
    {
        var outerVersion = Guid.NewGuid();
        var innerVersion = Guid.NewGuid();
        var main = CreateMainBlockFlow("outer-block", outerVersion);
        var outer = CreateMainBlockFlow("inner-block", innerVersion);
        var inner = CreateSimpleActivityFlow("inner-work");
        return (main, new Dictionary<Guid, ReactFlowDataModel>
        {
            [outerVersion] = outer,
            [innerVersion] = inner
        });
    }

    private static void AssertNestedBlocks(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        var outerLog = logs.Single(log => log.NodeId == "outer-block");
        var innerLog = logs.Single(log => log.NodeId == "inner-block");
        var workLog = logs.Single(log => log.NodeId == "inner-work");
        AssertEqual(string.Empty, outerLog.CallerReferenceId, "top-level block caller reference");
        AssertEqual("outer-block", innerLog.CallerReferenceId, "nested block caller reference");
        AssertEqual("inner-block", workLog.CallerReferenceId, "deep node caller reference");
        AssertTrue(logs.ToList().IndexOf(outerLog) < logs.ToList().IndexOf(innerLog), "outer block must precede nested block");
        AssertTrue(logs.ToList().IndexOf(innerLog) < logs.ToList().IndexOf(workLog), "nested block must precede deep work");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildBreakLoopFlow()
    {
        var main = CreateLoopWithFlowControl("break", "breakLoopNode");
        return (main, new Dictionary<Guid, ReactFlowDataModel>());
    }

    private static void AssertBreakLoopFlow(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        AssertEqual(0, logs.Count(log => log.NodeId == "break-work"), "work after break must never execute");
        var breakLogs = logs.Where(log => log.NodeId == "break-control").ToList();
        AssertEqual(1, breakLogs.Count, "break must trigger exactly once");
        var loopLogs = logs.Where(log => log.NodeId == "break-loop").ToList();
        AssertTrue(loopLogs.Any(log => log.Outputs.TryGetValue("LoopStatus", out var status) && status == "enter"), "loop must enter");
        AssertTrue(loopLogs.Any(log => log.Outputs.TryGetValue("LoopStatus", out var status) && status == "exit"), "break must exit the loop");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildContinueLoopFlow()
    {
        var main = CreateLoopWithFlowControl("continue", "continueLoopNode");
        return (main, new Dictionary<Guid, ReactFlowDataModel>());
    }

    private static void AssertContinueLoopFlow(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        AssertEqual(0, logs.Count(log => log.NodeId == "continue-work"), "work after continue must never execute");
        AssertEqual(3, logs.Count(log => log.NodeId == "continue-control"), "continue must trigger once per iteration");
        var loopLogs = logs.Where(log => log.NodeId == "continue-loop").ToList();
        AssertTrue(loopLogs.Any(log => log.Outputs.TryGetValue("LoopStatus", out var status) && status == "exit"), "loop must exit after all iterations");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildConditionalContinueFlow()
    {
        // Skips only the iteration where the current item equals 2.
        var conditions = new List<List<ResolvedConditionModel>>
        {
            new()
            {
                new ResolvedConditionModel
                {
                    FirstValue = "{{CurrentItem}}",
                    ComparisonOperator = ComparisonOperatorEnum.EqualTo,
                    SecondValue = "2"
                }
            }
        };
        var main = CreateLoopWithFlowControl("cond-continue", "continueLoopNode", conditions);
        return (main, new Dictionary<Guid, ReactFlowDataModel>());
    }

    private static void AssertConditionalContinueFlow(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        var workLogs = logs.Where(log => log.NodeId == "cond-continue-work").ToList();
        AssertEqual(2, workLogs.Count, "work must run on the two iterations the condition skips");
        AssertEqual(3, logs.Count(log => log.NodeId == "cond-continue-control"), "continue must trigger once per iteration");
        var loopLogs = logs.Where(log => log.NodeId == "cond-continue-loop").ToList();
        AssertTrue(loopLogs.Any(log => log.Outputs.TryGetValue("LoopStatus", out var status) && status == "exit"), "loop must exit after all iterations");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildAlwaysFalseContinueFlow()
    {
        var conditions = new List<List<ResolvedConditionModel>>
        {
            new()
            {
                new ResolvedConditionModel
                {
                    FirstValue = "{{CurrentItem}}",
                    ComparisonOperator = ComparisonOperatorEnum.EqualTo,
                    SecondValue = "no-such-item"
                }
            }
        };
        var main = CreateLoopWithFlowControl("pass-continue", "continueLoopNode", conditions);
        return (main, new Dictionary<Guid, ReactFlowDataModel>());
    }

    private static void AssertAlwaysFalseContinueFlow(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        AssertEqual(3, logs.Count(log => log.NodeId == "pass-continue-work"), "work must run on every iteration when the condition never holds");
        var controlLogs = logs.Where(log => log.NodeId == "pass-continue-control").ToList();
        AssertEqual(3, controlLogs.Count, "continue must trigger once per iteration");
        AssertTrue(controlLogs.All(log => log.Outputs.TryGetValue("Action", out var action) && action == "passthrough"), "non-matching iterations must fall through");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildConditionalBreakFlow()
    {
        // Breaks out when the current item equals 2: work runs on iteration 1 only.
        var conditions = new List<List<ResolvedConditionModel>>
        {
            new()
            {
                new ResolvedConditionModel
                {
                    FirstValue = "{{CurrentItem}}",
                    ComparisonOperator = ComparisonOperatorEnum.EqualTo,
                    SecondValue = "2"
                }
            }
        };
        var main = CreateLoopWithFlowControl("cond-break", "breakLoopNode", conditions);
        return (main, new Dictionary<Guid, ReactFlowDataModel>());
    }

    private static void AssertConditionalBreakFlow(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        AssertEqual(1, logs.Count(log => log.NodeId == "cond-break-work"), "work must run only before the matching iteration breaks the loop");
        AssertEqual(2, logs.Count(log => log.NodeId == "cond-break-control"), "break must trigger on the first two iterations only");
        var loopLogs = logs.Where(log => log.NodeId == "cond-break-loop").ToList();
        AssertTrue(loopLogs.Any(log => log.Outputs.TryGetValue("LoopStatus", out var status) && status == "exit"), "break must exit the loop early");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildAlwaysFalseBreakFlow()
    {
        var conditions = new List<List<ResolvedConditionModel>>
        {
            new()
            {
                new ResolvedConditionModel
                {
                    FirstValue = "{{CurrentItem}}",
                    ComparisonOperator = ComparisonOperatorEnum.EqualTo,
                    SecondValue = "no-such-item"
                }
            }
        };
        var main = CreateLoopWithFlowControl("pass-break", "breakLoopNode", conditions);
        return (main, new Dictionary<Guid, ReactFlowDataModel>());
    }

    private static void AssertAlwaysFalseBreakFlow(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        AssertEqual(3, logs.Count(log => log.NodeId == "pass-break-work"), "work must run on every iteration when the condition never holds");
        var controlLogs = logs.Where(log => log.NodeId == "pass-break-control").ToList();
        AssertEqual(3, controlLogs.Count, "break must trigger once per iteration");
        AssertTrue(controlLogs.All(log => log.Outputs.TryGetValue("Action", out var action) && action == "passthrough"), "non-matching iterations must fall through");
        var loopLogs = logs.Where(log => log.NodeId == "pass-break-loop").ToList();
        AssertTrue(loopLogs.Any(log => log.Outputs.TryGetValue("LoopStatus", out var status) && status == "exit"), "loop must exit normally after all iterations");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildBreakOutsideLoopFlow()
    {
        var start = Node("outside-start", "triggerNode", "manualTrigger");
        var control = Node("outside-break", "breakLoopNode", "BreakLoopNode");
        var end = Node("outside-end", "flowEndNode", "flowEndNode");
        var main = new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel> { start, control, end },
            Edges = new List<ReactFlowEdgeModel> { Edge(start.Id, control.Id), Edge(control.Id, end.Id) }
        };
        return (main, new Dictionary<Guid, ReactFlowDataModel>());
    }

    private static void AssertBreakOutsideLoopFails(FlowExecutionResult result)
    {
        AssertTrue(!result.IsSuccess, "break outside a loop must fail validation");
        AssertTrue((result.ErrorMessage ?? string.Empty).Contains("must be placed inside a loop body"), "validation must name the loop-body rule");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildContinueInsideRouterFlow()
    {
        var loopId = "router-continue-loop";
        var routerId = "router-continue-router";
        var loop = Node(loopId, "forLoopNode", "Loop",
            inputs: new[]
            {
                new ReactFlowNodeInput { Key = "LoopType", Value = "ForEachLoop" },
                new ReactFlowNodeInput { Key = "ListVariableName", Value = "{{items}}" }
            },
            mergeId: "router-continue-loop-merge");
        loop.Data.Outputs.Add(new ReactFlowNodeOutput
        {
            Key = "ItemVariableName",
            Value = new ReactFlowNodeOutputValue { Value = "{{CurrentItem}}", Enabled = true }
        });

        var flow = new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel>
            {
                Node("router-continue-start", "triggerNode", "manualTrigger"),
                loop,
                Node("router-continue-body-start", "branchStartNode", "branchStartNode"),
                Node(routerId, "conditionalNode", "ConditionalActivity",
                    branches: new[] { "router-continue-branch" },
                    mergeId: "router-continue-router-merge"),
                Node("router-continue-branch", "branchNode1", "DefaultBranch"),
                Node("router-continue-control", "continueLoopNode", "ContinueLoopNode"),
                Node("router-continue-work", "activityNode", "ActivityNode"),
                Node("router-continue-branch-end", "branchEndNode", "branchEndNode", parentId: routerId),
                Node("router-continue-router-merge", "mergeBranchesNode", "mergeBranchesNode"),
                Node("router-continue-loop-end", "branchEndNode", "branchEndNode", parentId: loopId),
                Node("router-continue-loop-merge", "mergeBranchesNode", "mergeBranchesNode"),
                Node("router-continue-end", "flowEndNode", "flowEndNode")
            },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge("router-continue-start", loopId),
                Edge(loopId, "router-continue-body-start"),
                Edge("router-continue-body-start", routerId),
                Edge(routerId, "router-continue-branch"),
                Edge("router-continue-branch", "router-continue-control"),
                Edge("router-continue-control", "router-continue-branch-end"),
                Edge("router-continue-branch-end", "router-continue-router-merge", sourceHandle: "branch-return"),
                Edge("router-continue-router-merge", "router-continue-work"),
                Edge("router-continue-work", "router-continue-loop-end"),
                Edge("router-continue-loop-end", "router-continue-loop-merge", sourceHandle: "branch-return"),
                Edge("router-continue-loop-merge", loopId, type: "loopBack", sourceHandle: "branch-return"),
                Edge("router-continue-loop-merge", "router-continue-end")
            }
        };
        return (flow, new Dictionary<Guid, ReactFlowDataModel>());
    }

    private static void AssertContinueInsideRouterFlow(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        AssertEqual(3, logs.Count(log => log.NodeId == "router-continue-control"), "the router branch must continue once per iteration");
        AssertEqual(0, logs.Count(log => log.NodeId == "router-continue-work"), "work after the router must never run while the branch keeps continuing");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildNestedLoopWithFlowControl(
        string prefix,
        string controlType)
    {
        var outerLoopId = $"{prefix}-outer-loop";
        var outerMergeId = $"{prefix}-outer-merge";
        var innerLoopId = $"{prefix}-inner-loop";
        var innerMergeId = $"{prefix}-inner-merge";

        var outerLoop = CreateForEachLoopNode(outerLoopId, outerMergeId);
        var innerLoop = CreateForEachLoopNode(innerLoopId, innerMergeId);

        var flow = new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel>
            {
                Node($"{prefix}-start", "triggerNode", "manualTrigger"),
                outerLoop,
                Node($"{prefix}-outer-body-start", "branchStartNode", "branchStartNode"),
                innerLoop,
                Node($"{prefix}-inner-body-start", "branchStartNode", "branchStartNode"),
                Node($"{prefix}-control", controlType, controlType),
                Node($"{prefix}-inner-work", "activityNode", "ActivityNode"),
                Node($"{prefix}-inner-branch-end", "branchEndNode", "branchEndNode", parentId: innerLoopId),
                Node(innerMergeId, "mergeBranchesNode", "mergeBranchesNode"),
                Node($"{prefix}-outer-work", "activityNode", "ActivityNode"),
                Node($"{prefix}-outer-branch-end", "branchEndNode", "branchEndNode", parentId: outerLoopId),
                Node(outerMergeId, "mergeBranchesNode", "mergeBranchesNode"),
                Node($"{prefix}-end", "flowEndNode", "flowEndNode")
            },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge($"{prefix}-start", outerLoopId),
                Edge(outerLoopId, $"{prefix}-outer-body-start"),
                Edge($"{prefix}-outer-body-start", innerLoopId),
                Edge(innerLoopId, $"{prefix}-inner-body-start"),
                Edge($"{prefix}-inner-body-start", $"{prefix}-control"),
                Edge($"{prefix}-control", $"{prefix}-inner-work"),
                Edge($"{prefix}-inner-work", $"{prefix}-inner-branch-end"),
                Edge($"{prefix}-inner-branch-end", innerMergeId, sourceHandle: "branch-return"),
                Edge(innerMergeId, innerLoopId, type: "loopBack", sourceHandle: "branch-return"),
                Edge(innerMergeId, $"{prefix}-outer-work"),
                Edge($"{prefix}-outer-work", $"{prefix}-outer-branch-end"),
                Edge($"{prefix}-outer-branch-end", outerMergeId, sourceHandle: "branch-return"),
                Edge(outerMergeId, outerLoopId, type: "loopBack", sourceHandle: "branch-return"),
                Edge(outerMergeId, $"{prefix}-end")
            }
        };
        return (flow, new Dictionary<Guid, ReactFlowDataModel>());
    }

    private static ReactFlowNodeModel CreateForEachLoopNode(string loopId, string mergeId)
    {
        var loop = Node(loopId, "forLoopNode", "Loop",
            inputs: new[]
            {
                new ReactFlowNodeInput { Key = "LoopType", Value = "ForEachLoop" },
                new ReactFlowNodeInput { Key = "ListVariableName", Value = "{{items}}" }
            },
            mergeId: mergeId);
        loop.Data.Outputs.Add(new ReactFlowNodeOutput
        {
            Key = "ItemVariableName",
            Value = new ReactFlowNodeOutputValue { Value = "{{CurrentItem}}", Enabled = true }
        });
        return loop;
    }

    private static void AssertNestedBreakExitsInnerOnly(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        AssertEqual(0, logs.Count(log => log.NodeId == "nested-break-inner-work"), "work after the inner break must never execute");
        AssertEqual(3, logs.Count(log => log.NodeId == "nested-break-control"), "the inner break must trigger once per outer iteration");
        AssertEqual(3, logs.Count(log => log.NodeId == "nested-break-outer-work"), "the outer loop must keep running after the inner break");
        AssertEqual(3, logs.Count(log => log.NodeId == "nested-break-inner-loop"
            && log.Outputs.TryGetValue("LoopStatus", out var status) && status == "enter"), "the inner loop must restart on each outer iteration");
    }

    private static void AssertNestedContinueSkipsInnerOnly(FlowExecutionResult result)
    {
        var logs = result.NodeLogs;
        AssertEqual(0, logs.Count(log => log.NodeId == "nested-continue-inner-work"), "work after the inner continue must never execute");
        AssertEqual(9, logs.Count(log => log.NodeId == "nested-continue-control"), "the inner continue must trigger for every inner iteration");
        AssertEqual(3, logs.Count(log => log.NodeId == "nested-continue-outer-work"), "the outer loop must keep running after the inner continue");
        AssertEqual(3, logs.Count(log => log.NodeId == "nested-continue-inner-loop"
            && log.Outputs.TryGetValue("LoopStatus", out var status) && status == "exit"), "the inner loop must exit once per outer iteration");
    }

    private static ReactFlowDataModel CreateLoopWithFlowControl(string prefix, string controlType, object? controlConditions = null)
    {
        var loopId = $"{prefix}-loop";
        var startId = $"{prefix}-start";
        var branchStartId = $"{prefix}-branch-start";
        var controlId = $"{prefix}-control";
        var workId = $"{prefix}-work";
        var branchEndId = $"{prefix}-branch-end";
        var mergeId = $"{prefix}-merge";
        var endId = $"{prefix}-end";

        var controlInputs = new List<ReactFlowNodeInput>();
        if (controlConditions is not null)
        {
            controlInputs.Add(new ReactFlowNodeInput { Key = "Conditions", Value = controlConditions });
        }

        var loopNode = Node(loopId, "forLoopNode", "Loop", inputs: new[] { new ReactFlowNodeInput { Key = "LoopType", Value = "ForEachLoop" }, new ReactFlowNodeInput { Key = "ListVariableName", Value = "{{items}}" } }, mergeId: mergeId);
        loopNode.Data.Outputs.Add(new ReactFlowNodeOutput { Key = "ItemVariableName", Value = new ReactFlowNodeOutputValue { Value = "{{CurrentItem}}", Enabled = true } });

        var flow = new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel>
            {
                Node(startId, "triggerNode", "manualTrigger"),
                loopNode,
                Node(branchStartId, "branchStartNode", "branchStartNode"),
                Node(controlId, controlType, controlType, inputs: controlInputs),
                Node(workId, "activityNode", "ActivityNode"),
                Node(branchEndId, "branchEndNode", "branchEndNode", parentId: loopId),
                Node(mergeId, "mergeBranchesNode", "mergeBranchesNode"),
                Node(endId, "flowEndNode", "flowEndNode")
            },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge(startId, loopId), Edge(loopId, branchStartId), Edge(branchStartId, controlId),
                Edge(controlId, workId), Edge(workId, branchEndId), Edge(branchEndId, mergeId, sourceHandle: "branch-return"),
                Edge(mergeId, loopId, type: "loopBack", sourceHandle: "branch-return"), Edge(mergeId, endId)
            }
        };
        return flow;
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildSimpleFlow()
        => (CreateSimpleActivityFlow("work"), new Dictionary<Guid, ReactFlowDataModel>());

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildBrokenSubFlow()
        => (CreateMainBlockFlow("call-missing-block", Guid.NewGuid()), new Dictionary<Guid, ReactFlowDataModel>());

    private static void AssertCallerFlipped(FlowExecutionResult result)
    {
        var callerLog = result.NodeLogs.Single(log => log.NodeId == "call-missing-block");
        AssertTrue(!callerLog.IsSuccess, "block caller log must be marked failed");
        AssertTrue(callerLog.Outputs.TryGetValue("Status", out var status) && status.Contains("failed"), "caller log must carry a failure status");
        AssertTrue(result.ErrorMessage?.Contains("Sub-flow graph not found") == true, "flow must fail with the sub-flow error");
    }

    private static void AssertAbortMarker(FlowExecutionResult result)
    {
        var marker = result.NodeLogs.Single(log => log.NodeId == "work");
        AssertTrue(!marker.IsSuccess, "in-flight node marker must be unsuccessful");
        AssertEqual("Execution aborted.", marker.Outputs["Status"], "abort marker status");
        AssertEqual(0, result.NodeLogs.Count(log => log.NodeId == "simple-end"), "aborted flow must not log the End node");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildSubFlowWithFailingNode()
    {
        var blockVersion = Guid.NewGuid();
        var main = CreateMainBlockFlow("call-broken-block", blockVersion);
        var block = CreateSimpleActivityFlow("broken-work");
        return (main, new Dictionary<Guid, ReactFlowDataModel> { [blockVersion] = block });
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildBlockCallingCancelFlow()
    {
        var blockVersion = Guid.NewGuid();
        var main = CreateMainBlockFlow("call-cancel-block", blockVersion);
        var block = CreateSimpleActivityFlow("work");
        return (main, new Dictionary<Guid, ReactFlowDataModel> { [blockVersion] = block });
    }

    private static void AssertAbortMarksCaller(FlowExecutionResult result)
    {
        var callerLog = result.NodeLogs.Single(log => log.NodeId == "call-cancel-block");
        AssertTrue(!callerLog.IsSuccess, "open sub-flow caller must be marked aborted");
        AssertEqual("Sub-flow execution aborted.", callerLog.Outputs["Status"], "caller abort status");
        AssertEqual(0, result.NodeLogs.Count(log => log.NodeId == "main-end"), "aborted flow must not log the End node");
    }

    private static void AssertCallerKeepsInnerStatus(FlowExecutionResult result)
    {
        var callerLog = result.NodeLogs.Single(log => log.NodeId == "call-broken-block");
        AssertTrue(!callerLog.IsSuccess, "block caller log must be marked failed");
        AssertTrue(callerLog.Outputs["Status"].Contains("boom"), "caller log must carry the failing node's status");
        var brokenLog = result.NodeLogs.Single(log => log.NodeId == "broken-work");
        AssertTrue(!brokenLog.IsSuccess, "failing node log must be unsuccessful");
        AssertTrue(
            result.NodeLogs.ToList().IndexOf(brokenLog) > result.NodeLogs.ToList().IndexOf(callerLog),
            "failing node log must follow the caller log so the remark names the failing node");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildNestedBlocksWithMissingInner()
    {
        var outerVersion = Guid.NewGuid();
        var innerVersion = Guid.NewGuid();
        var main = CreateMainBlockFlow("outer-block", outerVersion);
        var outer = CreateMainBlockFlow("inner-block", innerVersion);
        return (main, new Dictionary<Guid, ReactFlowDataModel> { [outerVersion] = outer });
    }

    private static void AssertNestedFailurePrefix(FlowExecutionResult result)
    {
        var outer = result.NodeLogs.Single(log => log.NodeId == "outer-block");
        var status = outer.Outputs["Status"];
        AssertTrue(status.Contains("Sub-flow graph not found"), "outer caller must carry the inner failure");
        AssertTrue(
            !status.StartsWith("Node execution has failed: Node execution has failed:", StringComparison.Ordinal),
            "nested caller status must be prefixed once");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildOuterLoopCallingAgent()
    {
        var agentVersion = Guid.NewGuid();
        var main = CreateLinearLoopFlow("main-loop", "items", "call-agent", agentVersion);
        var body = main.Nodes.Single(node => node.Id == "call-agent");
        body.Type = "callAgentNode";
        body.Data.SelectedBlock = null;
        body.Data.SelectedAgent = JsonDocument.Parse($"{{\"id\":\"{agentVersion}\"}}").RootElement;
        var agent = CreateSimpleActivityFlow("agent-work");
        return (main, new Dictionary<Guid, ReactFlowDataModel> { [agentVersion] = agent });
    }

    private static void AssertCallAgentLoopContext(FlowExecutionResult result)
    {
        var callerLogs = result.NodeLogs.Where(log => log.NodeId == "call-agent").ToList();
        AssertEqual(3, callerLogs.Count, "loop invocations of the agent");
        for (var i = 0; i < callerLogs.Count; i++)
        {
            AssertEqual("main-loop-loop", callerLogs[i].LoopReferenceId, $"agent caller {i} loop reference");
            AssertEqual(i, callerLogs[i].LoopIterationIndex, $"agent caller {i} iteration");
            AssertEqual(string.Empty, callerLogs[i].CallerReferenceId, $"agent caller {i} caller reference");

            var workLog = result.NodeLogs.First(log => log.NodeId == "agent-work" && log.LoopIterationIndex == i);
            AssertEqual("call-agent", workLog.CallerReferenceId, $"agent work {i} caller reference");
            AssertEqual("main-loop-loop", workLog.LoopReferenceId, $"agent work {i} loop reference");
        }
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildRepeatedCallAgent()
    {
        var agentVersion = Guid.NewGuid();
        var main = new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel>
            {
                Node("repeat-start", "triggerNode", "manualTrigger"),
                CallAgentNode("call-first", agentVersion,
                    new ReactFlowNodeInput { Key = "greeting", Value = "hello" },
                    new ReactFlowNodeInput { Key = "firstOnly", Value = "one" }),
                CallAgentNode("call-second", agentVersion,
                    new ReactFlowNodeInput { Key = "greeting", Value = "hi" }),
                Node("repeat-end", "flowEndNode", "flowEndNode")
            },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge("repeat-start", "call-first"),
                Edge("call-first", "call-second"),
                Edge("call-second", "repeat-end")
            }
        };
        var agent = CreateCaptureFlow(
            "repeat-work",
            """[{"name":"greeting","direction":"Input","defaultValue":"default","required":false}]""");
        return (main, new Dictionary<Guid, ReactFlowDataModel> { [agentVersion] = agent });
    }

    private static void AssertRepeatedCallAgent(FlowExecutionResult result)
    {
        var first = result.NodeLogs.Single(log => log.NodeId == "repeat-work" && log.CallerReferenceId == "call-first");
        var second = result.NodeLogs.Single(log => log.NodeId == "repeat-work" && log.CallerReferenceId == "call-second");
        AssertEqual("hello", first.Outputs["greeting"], "first call greeting");
        AssertEqual("one", first.Outputs["firstOnly"], "first call ad-hoc input");
        AssertEqual("hi", second.Outputs["greeting"], "second call greeting");
        AssertEqual("<missing>", second.Outputs["firstOnly"], "second call must not see the first call's ad-hoc input");
        AssertEqual("parent", result.OutputVariables!["greeting"]?.ToString(), "parent greeting restored");
        AssertTrue(!result.OutputVariables.ContainsKey("firstOnly"), "caller-created input removed from parent");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildLoopCallAgentWithBranchingInputs()
    {
        var agentVersion = Guid.NewGuid();
        var loopId = "loop-input-loop";
        var routerId = "loop-input-router";
        var routerMergeId = "loop-input-router-merge";
        var loopMergeId = "loop-input-merge";

        var loop = Node(loopId, "forLoopNode", "Loop",
            inputs: new[]
            {
                new ReactFlowNodeInput { Key = "LoopType", Value = "ForEachLoop" },
                new ReactFlowNodeInput { Key = "ListVariableName", Value = "{{items}}" }
            },
            mergeId: loopMergeId);
        loop.Data.Outputs.Add(new ReactFlowNodeOutput
        {
            Key = "ItemVariableName",
            Value = new ReactFlowNodeOutputValue { Value = "{{CurrentItem}}", Enabled = true }
        });

        var branchOneConditions = JsonDocument.Parse(
            """[[{"firstValue":"{{CurrentItem}}","comparisonOperator":"EqualTo","secondValue":"1"}]]""").RootElement;

        var main = new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel>
            {
                Node("loop-input-start", "triggerNode", "manualTrigger"),
                loop,
                Node("loop-input-body-start", "branchStartNode", "branchStartNode"),
                Node(routerId, "conditionalNode", "ConditionalActivity",
                    branches: new[] { "loop-input-branch-one", "loop-input-branch-default" },
                    mergeId: routerMergeId),
                Node("loop-input-branch-one", "branchNode1", "CurrentItemIsOne",
                    inputs: new[] { new ReactFlowNodeInput { Key = "Conditions", Value = branchOneConditions } }),
                CallAgentNode("loop-input-call-one", agentVersion,
                    new ReactFlowNodeInput { Key = "picked", Value = "{{CurrentItem}}" },
                    new ReactFlowNodeInput { Key = "firstOnly", Value = "one" }),
                Node("loop-input-branch-one-end", "branchEndNode", "branchEndNode", parentId: routerId),
                Node("loop-input-branch-default", "branchNode1", "DefaultBranch"),
                CallAgentNode("loop-input-call-default", agentVersion,
                    new ReactFlowNodeInput { Key = "picked", Value = "{{CurrentItem}}" }),
                Node("loop-input-branch-default-end", "branchEndNode", "branchEndNode", parentId: routerId),
                Node(routerMergeId, "mergeBranchesNode", "mergeBranchesNode"),
                Node("loop-input-branch-end", "branchEndNode", "branchEndNode", parentId: loopId),
                Node(loopMergeId, "mergeBranchesNode", "mergeBranchesNode"),
                Node("loop-input-end", "flowEndNode", "flowEndNode")
            },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge("loop-input-start", loopId),
                Edge(loopId, "loop-input-body-start"),
                Edge("loop-input-body-start", routerId),
                Edge(routerId, "loop-input-branch-one"),
                Edge("loop-input-branch-one", "loop-input-call-one"),
                Edge("loop-input-call-one", "loop-input-branch-one-end"),
                Edge("loop-input-branch-one-end", routerMergeId, sourceHandle: "branch-return"),
                Edge(routerId, "loop-input-branch-default"),
                Edge("loop-input-branch-default", "loop-input-call-default"),
                Edge("loop-input-call-default", "loop-input-branch-default-end"),
                Edge("loop-input-branch-default-end", routerMergeId, sourceHandle: "branch-return"),
                Edge(routerMergeId, "loop-input-branch-end"),
                Edge("loop-input-branch-end", loopMergeId, sourceHandle: "branch-return"),
                Edge(loopMergeId, loopId, type: "loopBack", sourceHandle: "branch-return"),
                Edge(loopMergeId, "loop-input-end")
            }
        };
        var agent = CreateCaptureFlow("loop-input-work");
        return (main, new Dictionary<Guid, ReactFlowDataModel> { [agentVersion] = agent });
    }

    private static void AssertLoopCallAgentWithBranchingInputs(FlowExecutionResult result)
    {
        var logs = result.NodeLogs.Where(log => log.NodeId == "loop-input-work").ToList();
        AssertEqual(2, logs.Count, "both loop iterations must call the subflow");
        var first = logs.Single(log => log.LoopIterationIndex == 0);
        var second = logs.Single(log => log.LoopIterationIndex == 1);
        AssertEqual("1", first.Outputs["picked"], "first iteration input");
        AssertEqual("one", first.Outputs["firstOnly"], "first iteration ad-hoc input");
        AssertEqual("2", second.Outputs["picked"], "second iteration input");
        AssertEqual("<missing>", second.Outputs["firstOnly"], "second iteration must not see the first iteration's ad-hoc input");
        AssertTrue(!result.OutputVariables!.ContainsKey("firstOnly"), "iteration-only input removed after the loop");
        AssertTrue(!result.OutputVariables.ContainsKey("picked"), "call-only input removed after the loop");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildNestedCallAgentInputs()
    {
        var outerVersion = Guid.NewGuid();
        var innerVersion = Guid.NewGuid();

        var main = new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel>
            {
                Node("nested-input-start", "triggerNode", "manualTrigger"),
                CallAgentNode("call-outer", outerVersion,
                    new ReactFlowNodeInput { Key = "tag", Value = "outer" },
                    new ReactFlowNodeInput { Key = "outerOnly", Value = "o" }),
                Node("nested-input-end", "flowEndNode", "flowEndNode")
            },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge("nested-input-start", "call-outer"),
                Edge("call-outer", "nested-input-end")
            }
        };
        var outer = CreateCaptureNestedFlow("outer", innerVersion);
        var inner = CreateCaptureFlow("inner-work");
        return (main, new Dictionary<Guid, ReactFlowDataModel>
        {
            [outerVersion] = outer,
            [innerVersion] = inner
        });
    }

    private static ReactFlowDataModel CreateCaptureNestedFlow(string prefix, Guid innerVersion)
    {
        var start = Node($"{prefix}-start", "triggerNode", "manualTrigger");
        var before = Node("outer-before", "activityNode", "ActivityNode");
        var callInner = CallAgentNode("call-inner", innerVersion,
            new ReactFlowNodeInput { Key = "tag", Value = "inner" },
            new ReactFlowNodeInput { Key = "innerOnly", Value = "i" });
        var after = Node("outer-after", "activityNode", "ActivityNode");
        var end = Node($"{prefix}-end", "flowEndNode", "flowEndNode");
        return new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel> { start, before, callInner, after, end },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge(start.Id, before.Id),
                Edge(before.Id, callInner.Id),
                Edge(callInner.Id, after.Id),
                Edge(after.Id, end.Id)
            }
        };
    }

    private static void AssertNestedCallAgentInputs(FlowExecutionResult result)
    {
        var before = result.NodeLogs.Single(log => log.NodeId == "outer-before");
        var inner = result.NodeLogs.Single(log => log.NodeId == "inner-work");
        var after = result.NodeLogs.Single(log => log.NodeId == "outer-after");
        AssertEqual("outer", before.Outputs["tag"], "outer subflow input");
        AssertEqual("o", before.Outputs["outerOnly"], "outer subflow ad-hoc input");
        AssertEqual("inner", inner.Outputs["tag"], "inner subflow resolves its own input");
        AssertEqual("i", inner.Outputs["innerOnly"], "inner subflow ad-hoc input");
        AssertEqual("outer", after.Outputs["tag"], "outer input restored after inner returns");
        AssertEqual("o", after.Outputs["outerOnly"], "outer ad-hoc input stays inside outer subflow");
        AssertEqual("<missing>", after.Outputs["innerOnly"], "inner input removed after returning to outer");
        AssertEqual("parent", result.OutputVariables!["tag"]?.ToString(), "parent variable restored after outer returns");
        AssertTrue(!result.OutputVariables.ContainsKey("outerOnly"), "outer-only input removed from parent");
        AssertTrue(!result.OutputVariables.ContainsKey("innerOnly"), "inner-only input removed from parent");
    }

    private static (ReactFlowDataModel Main, Dictionary<Guid, ReactFlowDataModel> SubFlows) BuildCallAgentWritingOutputs()
    {
        var agentVersion = Guid.NewGuid();
        var main = new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel>
            {
                Node("output-start", "triggerNode", "manualTrigger"),
                CallAgentNode("call-output", agentVersion,
                    new ReactFlowNodeInput { Key = "greeting", Value = "hello" },
                    new ReactFlowNodeInput { Key = "firstOnly", Value = "one" }),
                Node("output-end", "flowEndNode", "flowEndNode")
            },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge("output-start", "call-output"),
                Edge("call-output", "output-end")
            }
        };
        var agent = CreateCaptureFlow(
            "output-work",
            """[{"name":"greeting","direction":"Input","defaultValue":"default","required":false}]""");
        return (main, new Dictionary<Guid, ReactFlowDataModel> { [agentVersion] = agent });
    }

    private static void AssertCallAgentWritingOutputs(FlowExecutionResult result)
    {
        var work = result.NodeLogs.Single(log => log.NodeId == "output-work");
        AssertEqual("hello", work.Outputs["greeting"], "subflow sees its seeded input");
        AssertEqual("one", work.Outputs["firstOnly"], "subflow sees its ad-hoc input");
        AssertEqual("from-subflow", result.OutputVariables!["summary"]?.ToString(), "node-written output stays visible in parent");
        AssertEqual("parent", result.OutputVariables["greeting"]?.ToString(), "parent variable restored over node write to seeded input");
        AssertTrue(!result.OutputVariables.ContainsKey("firstOnly"), "seeded ad-hoc input removed despite node write");
    }

    private static ReactFlowDataModel CreateCaptureFlow(string activityId, string? inputOutputObject = null)
    {
        var start = Node($"{activityId}-start", "triggerNode", "manualTrigger");
        var activity = Node(activityId, "activityNode", "ActivityNode");
        var end = Node($"{activityId}-end", "flowEndNode", "flowEndNode");
        return new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel> { start, activity, end },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge(start.Id, activity.Id),
                Edge(activity.Id, end.Id)
            },
            InputOutputObject = inputOutputObject
        };
    }

    private static ReactFlowNodeModel CallAgentNode(string id, Guid agentVersion, params ReactFlowNodeInput[] inputs)
    {
        var node = Node(id, "callAgentNode", "Call Agent", inputs: inputs);
        node.Data.SelectedAgent = JsonDocument.Parse($"{{\"id\":\"{agentVersion}\"}}").RootElement;
        return node;
    }

    private static ReactFlowDataModel CreateLinearLoopFlow(string prefix, string listVariable, string bodyNodeId, Guid? blockVersion)
    {
        var loopId = $"{prefix}-loop";
        var startId = $"{prefix}-start";
        var branchStartId = $"{prefix}-branch-start";
        var branchEndId = $"{prefix}-branch-end";
        var mergeId = $"{prefix}-merge";
        var endId = $"{prefix}-end";

        var body = blockVersion.HasValue
            ? Node(bodyNodeId, "blockNode", "CallBlockNode", selectedBlock: blockVersion.Value)
            : Node(bodyNodeId, "activityNode", "ActivityNode");
        body.Data.Inputs.Add(new ReactFlowNodeInput { Key = "ListVariableName", Value = listVariable });

        var flow = new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel>
            {
                Node(startId, "triggerNode", "manualTrigger"),
                Node(loopId, "forLoopNode", "Loop", inputs: new[] { new ReactFlowNodeInput { Key = "LoopType", Value = "ForEachLoop" }, new ReactFlowNodeInput { Key = "ListVariableName", Value = $"{{{{{listVariable}}}}}" } }, mergeId: mergeId),
                Node(branchStartId, "branchStartNode", "branchStartNode"),
                body,
                Node(branchEndId, "branchEndNode", "branchEndNode", parentId: loopId),
                Node(mergeId, "mergeBranchesNode", "mergeBranchesNode"),
                Node(endId, "flowEndNode", "flowEndNode")
            },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge(startId, loopId), Edge(loopId, branchStartId), Edge(branchStartId, bodyNodeId),
                Edge(bodyNodeId, branchEndId), Edge(branchEndId, mergeId, sourceHandle: "branch-return"),
                Edge(mergeId, loopId, type: "loopBack", sourceHandle: "branch-return"), Edge(mergeId, endId)
            }
        };
        return flow;
    }

    private static ReactFlowDataModel CreateMainBlockFlow(string blockNodeId, Guid blockVersion)
    {
        var start = Node("main-start", "triggerNode", "manualTrigger");
        var block = Node(blockNodeId, "blockNode", "CallBlockNode", selectedBlock: blockVersion);
        var end = Node("main-end", "flowEndNode", "flowEndNode");
        return new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel> { start, block, end },
            Edges = new List<ReactFlowEdgeModel> { Edge(start.Id, block.Id), Edge(block.Id, end.Id) }
        };
    }

    private static ReactFlowDataModel CreateSimpleActivityFlow(string activityId)
    {
        var start = Node("simple-start", "triggerNode", "manualTrigger");
        var activity = Node(activityId, "activityNode", "ActivityNode");
        var end = Node("simple-end", "flowEndNode", "flowEndNode");
        return new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel> { start, activity, end },
            Edges = new List<ReactFlowEdgeModel> { Edge(start.Id, activity.Id), Edge(activity.Id, end.Id) }
        };
    }

    private static ReactFlowDataModel CreateRouterFlow(string prefix)
    {
        var start = Node($"{prefix}-start", "triggerNode", "manualTrigger");
        var router = Node("router", "conditionalNode", "ConditionalActivity", branches: new[] { "default-branch" }, mergeId: "router-merge");
        var branch = Node("default-branch", "branchNode1", "DefaultBranch");
        var work = Node("router-work", "activityNode", "ActivityNode");
        var branchEnd = Node("router-branch-end", "branchEndNode", "branchEndNode", parentId: "router");
        var merge = Node("router-merge", "mergeBranchesNode", "mergeBranchesNode");
        var end = Node("router-end", "flowEndNode", "flowEndNode");
        return new ReactFlowDataModel
        {
            Nodes = new List<ReactFlowNodeModel> { start, router, branch, work, branchEnd, merge, end },
            Edges = new List<ReactFlowEdgeModel>
            {
                Edge(start.Id, router.Id), Edge(router.Id, branch.Id), Edge(branch.Id, work.Id),
                Edge(work.Id, branchEnd.Id), Edge(branchEnd.Id, merge.Id, sourceHandle: "branch-return"), Edge(merge.Id, end.Id)
            }
        };
    }

    private static ReactFlowNodeModel Node(
        string id,
        string type,
        string name,
        IEnumerable<ReactFlowNodeInput>? inputs = null,
        string? parentId = null,
        Guid? selectedBlock = null,
        IEnumerable<string>? branches = null,
        string? mergeId = null)
    {
        var data = new ReactFlowNodeData
        {
            Name = name,
            Label = name,
            Inputs = inputs?.ToList() ?? [],
            CustomParentId = parentId,
            Branches = branches?.ToList(),
            MergeBranchesNodeId = mergeId
        };
        if (selectedBlock.HasValue)
        {
            data.SelectedBlock = JsonDocument.Parse($"{{\"id\":\"{selectedBlock.Value}\"}}").RootElement;
        }
        return new ReactFlowNodeModel { Id = id, Type = type, Data = data };
    }

    private static ReactFlowEdgeModel Edge(string source, string target, string? type = null, string? sourceHandle = null)
        => new() { Id = $"{source}->{target}", Source = source, Target = target, Type = type, SourceHandle = sourceHandle };

    private static void AssertEqual<T>(T expected, T actual, string message)
    {
        if (!EqualityComparer<T>.Default.Equals(expected, actual))
            throw new InvalidOperationException($"{message}: expected '{expected}', got '{actual}'.");
    }

    private static void AssertTrue(bool condition, string message)
    {
        if (!condition)
            throw new InvalidOperationException(message);
    }

    private sealed class DictionaryFlowProvider(Dictionary<Guid, ReactFlowDataModel> flows) : IFlowGraphProvider
    {
        public Task<ReactFlowDataModel?> GetFlowGraphAsync(Guid flowVersionId, CancellationToken cancellationToken = default)
            => Task.FromResult(flows.TryGetValue(flowVersionId, out var flow) ? flow : null);
    }

    // Cancels the run while the sub-flow graph is being loaded: the caller log has already been
    // written and flipped at that moment, so this exercises the single-row abort path.
    private sealed class CancellingOnLoadFlowProvider(
        Dictionary<Guid, ReactFlowDataModel> flows,
        CancellationTokenSource cts) : IFlowGraphProvider
    {
        public Task<ReactFlowDataModel?> GetFlowGraphAsync(Guid flowVersionId, CancellationToken cancellationToken = default)
        {
            cts.Cancel();
            cancellationToken.ThrowIfCancellationRequested();
            return Task.FromResult(flows.TryGetValue(flowVersionId, out var flow) ? flow : null);
        }
    }

    private sealed class RecordingNodeProcessor : INodeProcessor
    {
        public Task<NodeExecutionResult> ExecuteAsync(ReactFlowNodeModel node, FlowExecutionContext context, CancellationToken cancellationToken = default)
        {
            return Task.FromResult(new NodeExecutionResult
            {
                IsSuccess = true,
                NodeLog = new NodeExecutionLog
                {
                    NodeId = node.Id,
                    NodeName = node.Data.Label,
                    NodeUniqueName = node.Data.Name,
                    IsSuccess = true,
                    CallerReferenceId = context.CallerReferenceId,
                    LoopReferenceId = context.LoopReferenceId,
                    LoopIterationIndex = context.LoopIterationIndex
                }
            });
        }
    }

    private sealed class CaptureNodeProcessor(params string[] keys) : INodeProcessor
    {
        public Dictionary<string, object?>? OutputValues { get; init; }

        public Task<NodeExecutionResult> ExecuteAsync(ReactFlowNodeModel node, FlowExecutionContext context, CancellationToken cancellationToken = default)
        {
            var outputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (var key in keys)
            {
                outputs[key] = context.TryGet(key, out var value)
                    ? value?.ToString() ?? "<null>"
                    : "<missing>";
            }

            return Task.FromResult(new NodeExecutionResult
            {
                IsSuccess = true,
                OutputValues = OutputValues ?? new Dictionary<string, object?>(),
                NodeLog = new NodeExecutionLog
                {
                    NodeId = node.Id,
                    NodeName = node.Data.Label,
                    NodeUniqueName = node.Data.Name,
                    IsSuccess = true,
                    Outputs = outputs,
                    CallerReferenceId = context.CallerReferenceId,
                    LoopReferenceId = context.LoopReferenceId,
                    LoopIterationIndex = context.LoopIterationIndex
                }
            });
        }
    }

    private sealed class CancellingNodeProcessor(CancellationTokenSource cts, string nodeId) : INodeProcessor
    {
        private readonly RecordingNodeProcessor _inner = new();

        public Task<NodeExecutionResult> ExecuteAsync(ReactFlowNodeModel node, FlowExecutionContext context, CancellationToken cancellationToken = default)
        {
            if (node.Id == nodeId)
            {
                cts.Cancel();
                cancellationToken.ThrowIfCancellationRequested();
            }

            return _inner.ExecuteAsync(node, context, cancellationToken);
        }
    }

    private sealed class FailingNodeProcessor(string nodeId) : INodeProcessor
    {
        public Task<NodeExecutionResult> ExecuteAsync(ReactFlowNodeModel node, FlowExecutionContext context, CancellationToken cancellationToken = default)
        {
            var isTarget = node.Id == nodeId;
            return Task.FromResult(new NodeExecutionResult
            {
                IsSuccess = !isTarget,
                NodeLog = new NodeExecutionLog
                {
                    NodeId = node.Id,
                    NodeName = node.Data.Label,
                    NodeUniqueName = node.Data.Name,
                    IsSuccess = !isTarget,
                    Outputs = isTarget
                        ? new Dictionary<string, string> { ["Status"] = "boom: failing node" }
                        : new Dictionary<string, string>(),
                    CallerReferenceId = context.CallerReferenceId,
                    LoopReferenceId = context.LoopReferenceId,
                    LoopIterationIndex = context.LoopIterationIndex
                }
            });
        }
    }
}