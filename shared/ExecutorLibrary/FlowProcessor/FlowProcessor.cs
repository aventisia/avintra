using ExecutorLibrary.FlowProcessor.Helpers;
using ExecutorLibrary.FlowProcessor.State;
using ExecutorLibrary.Helpers;
using NodeLibrary.Models;
using System.Data;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace ExecutorLibrary.FlowProcessor;

public class FlowProcessor
{
    private const int DefaultMaxExecutedNodeVisits = 10_000;
    private const int DefaultMaxLoopIterations = 1_000;
    private static readonly TimeSpan DefaultExecutionTimeout = TimeSpan.FromMinutes(10);

    private readonly INodeProcessor _nodeProcessor;
    private readonly IFlowGraphProvider? _flowGraphProvider;
    private readonly int _maxExecutedNodeVisits;
    private readonly int _maxLoopIterations;
    private readonly TimeSpan _executionTimeout;

    public FlowProcessor(
        INodeProcessor nodeProcessor,
        int maxExecutedNodeVisits = DefaultMaxExecutedNodeVisits,
        int maxLoopIterations = DefaultMaxLoopIterations,
        TimeSpan? executionTimeout = null)
        : this(nodeProcessor, null, maxExecutedNodeVisits, maxLoopIterations, executionTimeout)
    {
    }

    public FlowProcessor(
        INodeProcessor nodeProcessor,
        IFlowGraphProvider? flowGraphProvider,
        int maxExecutedNodeVisits = DefaultMaxExecutedNodeVisits,
        int maxLoopIterations = DefaultMaxLoopIterations,
        TimeSpan? executionTimeout = null)
    {
        _nodeProcessor = nodeProcessor;
        _flowGraphProvider = flowGraphProvider;
        _maxExecutedNodeVisits = maxExecutedNodeVisits;
        _maxLoopIterations = maxLoopIterations;
        _executionTimeout = executionTimeout ?? DefaultExecutionTimeout;
    }

    public async Task<FlowExecutionResult> ExecuteAsync(
        ReactFlowDataModel flow,
        Dictionary<string, object?>? initialVariables = null,
        CancellationToken cancellationToken = default,
        Action<string>? onNodeProgress = null,
        Action<NodeExecutionLog>? onNodeCompleted = null,
        Action<string, string>? onEdgeTraversed = null)
    {
        var startTime = DateTimeOffset.UtcNow;
        var flowExecutionContext = new FlowExecutionContext();

        if (initialVariables is not null)
        {
            foreach (var kvp in initialVariables)
            {
                flowExecutionContext.Set(kvp.Key, kvp.Value);
            }
        }

        // Seed the top-level flow's declared trigger inputs with their default values,
        // mirroring the sub-flow input seeding logic. This restores the legacy NodeExecutor
        // behavior where a flow input such as "var1" (default 150) was available as a live
        // context variable. Explicitly-provided initial variables win over defaults.
        foreach (var declaredInput in ParseTriggerInputs(flow.InputOutputObject))
        {
            if (flowExecutionContext.TryGet(declaredInput.Name, out _))
            {
                continue;
            }

            if (declaredInput.DefaultValue is not null)
            {
                flowExecutionContext.Set(declaredInput.Name, flowExecutionContext.ResolveTemplateObject(declaredInput.DefaultValue));
            }
        }

        var logs = new List<NodeExecutionLog>();
        var conditionalStates = new Dictionary<string, ConditionalBranchState>(StringComparer.OrdinalIgnoreCase);
        var loopStates = new Dictionary<string, LoopState>(StringComparer.OrdinalIgnoreCase);
        var executionStack = new Stack<FlowExecutionFrame>();

        var validationError = FlowValidationHelper.IsValidFlowGraph(flow);
        if (!string.IsNullOrWhiteSpace(validationError))
        {
            return CreateFailedResult(startTime, logs, validationError);
        }

        var currentNodeId = flow.Nodes.FirstOrDefault(n => IsStartNodeType(n.Type))?.Id
            ?? throw new InvalidOperationException("Start node not found in the flow.");

        var executedNodeVisits = 0;
        ReactFlowNodeModel? inFlightNode = null;

        try
        {
            while (!string.IsNullOrWhiteSpace(currentNodeId))
            {
                cancellationToken.ThrowIfCancellationRequested();

                if (DateTimeOffset.UtcNow - startTime > _executionTimeout)
                {
                    throw new TimeoutException($"Flow execution exceeded timeout of {_executionTimeout.TotalSeconds} seconds.");
                }

                executedNodeVisits++;
                if (executedNodeVisits > _maxExecutedNodeVisits)
                {
                    throw new InvalidOperationException($"Flow execution exceeded maximum node visit limit of {_maxExecutedNodeVisits}.");
                }

                var node = flow.Nodes.FirstOrDefault(n => n.Id == currentNodeId);
                if (node is null) return CreateFailedResult(startTime, logs, $"Node not found: {currentNodeId}");

                onNodeProgress?.Invoke(node.Id);
                inFlightNode = node;

                var (edgeId, nextNodeId, enteredSubFlow) = await ProcessNodeAndGetNextEdgeAsync(
                    node,
                    flow,
                    flowExecutionContext,
                    logs,
                    conditionalStates,
                    loopStates,
                    executionStack,
                    cancellationToken,
                    onNodeCompleted);
                inFlightNode = null;

                if (!string.IsNullOrWhiteSpace(edgeId) && !string.IsNullOrWhiteSpace(nextNodeId))
                {
                    onEdgeTraversed?.Invoke(edgeId, nextNodeId);
                }

                if (nextNodeId is null)
                {
                    if (executionStack.Count > 0)
                    {
                        var frame = executionStack.Pop();
                        flow = frame.Flow;
                        conditionalStates = frame.ConditionalStates;
                        loopStates = frame.LoopStates;
                        currentNodeId = frame.ReturnNodeId;

                        // Restore the caller context to the enclosing frame's caller (or empty for
                        // the top-level flow) so subsequent nodes/logs are attributed correctly.
                        flowExecutionContext.CallerReferenceId =
                            executionStack.Count > 0 ? executionStack.Peek().CallerNodeId : string.Empty;
                        flowExecutionContext.LoopReferenceId = frame.PreviousLoopReferenceId;
                        flowExecutionContext.LoopIterationIndex = frame.PreviousLoopIterationIndex;
                        RestoreSubFlowInputs(flowExecutionContext, frame.SeededInputs);

                        // Mark the parent sub-flow caller node (block/callAgent) as completed
                        // so the Studio canvas flips its spinner to a success indicator once
                        // the nested sub-flow actually finishes.
                        if (!string.IsNullOrWhiteSpace(frame.CallerNodeId))
                        {
                            var callerNode = flow.Nodes.FirstOrDefault(n => n.Id == frame.CallerNodeId);
                            if (callerNode is not null)
                            {
                                var callerLog = frame.CallerLog;
                                if (callerLog is not null)
                                {
                                    callerLog.IsSuccess = true;
                                    onNodeCompleted?.Invoke(callerLog);
                                }
                            }
                        }

                        // Highlight the visible edge from the sub-flow node to the next
                        // master-flow node now that execution is actually leaving the sub-flow.
                        if (!string.IsNullOrWhiteSpace(frame.ReturnEdgeId) && !string.IsNullOrWhiteSpace(currentNodeId))
                        {
                            onEdgeTraversed?.Invoke(frame.ReturnEdgeId, currentNodeId);
                        }

                        continue;
                    }

                    return CreateCompletedResult(startTime, logs, flowExecutionContext);
                }

                if (enteredSubFlow is not null)
                {
                    flow = enteredSubFlow;

                    // Switch to the sub-flow's isolated router/loop state so that branches
                    // and loops inside the sub-flow are evaluated independently of any prior
                    // invocation (critical when a block/callAgent is called inside a loop).
                    var frame = executionStack.Peek();
                    conditionalStates = frame.SubFlowConditionalStates;
                    loopStates = frame.SubFlowLoopStates;
                }

                currentNodeId = nextNodeId;
            }

            return CreateCompletedResult(startTime, logs, flowExecutionContext);
        }
        catch (OperationCanceledException)
        {
            // Stamp the node that was running when cancellation hit so the run canvas can
            // highlight where a user abort stopped the flow. A node whose log is already
            // unsuccessful (the sub-flow caller log, flipped by the catch below) already has
            // its one row and must not get a second marker.
            if (inFlightNode is not null)
            {
                var lastInFlightLog = logs.LastOrDefault(log => log.NodeId == inFlightNode.Id);
                if (lastInFlightLog is null || lastInFlightLog.IsSuccess)
                {
                    CompleteSupportNode(inFlightNode, logs, flowExecutionContext, onNodeCompleted, new NodeExecutionLog
                    {
                        IsSuccess = false,
                        Outputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
                        {
                            ["Status"] = "Execution aborted."
                        }
                    });
                }
            }

            MarkOpenSubFlowCallers(executionStack, "Sub-flow execution aborted.", onNodeCompleted);
            return CreateAbortedResult(startTime, logs);
        }
        catch (Exception ex)
        {
            // Reuse the failing node's status text so the job remark keeps the detailed reason.
            var failureStatus = logs.LastOrDefault(log => !log.IsSuccess)?.Outputs.GetValueOrDefault("Status");
            MarkOpenSubFlowCallers(executionStack, DescribeFailure(failureStatus, ex.Message), onNodeCompleted);
            return CreateFailedResult(startTime, logs, ex.Message);
        }
    }

    private async Task<(string? EdgeId, string? NextNodeId, ReactFlowDataModel? EnteredSubFlow)> ProcessNodeAndGetNextEdgeAsync(
        ReactFlowNodeModel node,
        ReactFlowDataModel flow,
        FlowExecutionContext flowExecutionContext,
        List<NodeExecutionLog> logs,
        Dictionary<string, ConditionalBranchState> conditionalStates,
        Dictionary<string, LoopState> loopStates,
        Stack<FlowExecutionFrame> executionStack,
        CancellationToken cancellationToken,
        Action<NodeExecutionLog>? onNodeCompleted = null)
    {
        if (node.Data?.IsDisabled == true)
        {
            var disabledEdge = FindNextEdge(flow, node.Id);
            return (disabledEdge?.Id, disabledEdge?.Target, null);
        }

        switch (node.Type)
        {
            case "triggerNode":
            case "plusNode":
            case "mergeBranchesNode":
            case "branchStartNode":
                var supportEdge = FindNextEdge(flow, node.Id);
                CompleteSupportNode(node, logs, flowExecutionContext, onNodeCompleted);
                if (string.Equals(node.Type, "mergeBranchesNode", StringComparison.OrdinalIgnoreCase))
                {
                    var completedLoop = loopStates.Values.FirstOrDefault(loop =>
                        loop.IsCompleted && string.Equals(loop.MergeBranchesNodeId, node.Id, StringComparison.OrdinalIgnoreCase));
                    if (completedLoop is not null)
                    {
                        loopStates.Remove(completedLoop.Id);
                        SetLoopContext(
                            flowExecutionContext,
                            completedLoop.PreviousLoopReferenceId,
                            completedLoop.PreviousLoopIterationIndex);
                    }
                }
                return (supportEdge?.Id, supportEdge?.Target, null);

            case "branchNode1":
                var (branchNext, branchLog) = await ProcessBranchNode1Async(node, flow, flowExecutionContext, cancellationToken);
                var branchEdge = FindNextEdge(flow, node.Id, branchNext);
                CompleteSupportNode(node, logs, flowExecutionContext, onNodeCompleted, branchLog);
                return (branchEdge?.Id, branchNext, null);

            case "activityNode":
            case "aiNode":
            case "cloudConnectorNode":
                var execNext = await ProcessExecutableNodeAsync(node, flow, flowExecutionContext, logs, cancellationToken, onNodeCompleted);
                var execEdge = string.IsNullOrWhiteSpace(execNext) ? null : FindNextEdge(flow, node.Id, execNext);
                return (execEdge?.Id, execNext, null);

            case "flowEndNode":
                // End node is visual/terminator only: signal completion without logging
                // a per-node entry so the last meaningful executed node remains visible.
                return (null, null, null);

            case "conditionalNode":
                var (conditionalNext, routerLog) = ProcessConditionalNode(node, flow, flowExecutionContext, conditionalStates);
                var conditionalEdge = string.IsNullOrWhiteSpace(conditionalNext) ? null : FindNextEdge(flow, node.Id, conditionalNext);
                CompleteSupportNode(node, logs, flowExecutionContext, onNodeCompleted, routerLog);
                return (conditionalEdge?.Id, conditionalNext, null);

            case "branchEndNode":
                var branchEndCallerReferenceId = flowExecutionContext.CallerReferenceId;
                var branchEndLoopReferenceId = flowExecutionContext.LoopReferenceId;
                var branchEndLoopIterationIndex = flowExecutionContext.LoopIterationIndex;
                var (branchEndNext, loopContinuationLog) = ProcessBranchEndNode(node, flow, flowExecutionContext, conditionalStates, loopStates);
                var branchEndEdge = string.IsNullOrWhiteSpace(branchEndNext) ? null : FindNextEdge(flow, node.Id, branchEndNext);
                // Log the branchEnd first so it stays keyed to the iteration that just
                // finished; the loop continuation log then opens the next iteration.
                CompleteSupportNode(
                    node,
                    logs,
                    flowExecutionContext,
                    onNodeCompleted,
                    callerReferenceId: branchEndCallerReferenceId,
                    loopReferenceId: branchEndLoopReferenceId,
                    loopIterationIndex: branchEndLoopIterationIndex);
                if (loopContinuationLog is not null)
                {
                    var parentLoopNodeId = node.Data?.CustomParentId;
                    if (!string.IsNullOrWhiteSpace(parentLoopNodeId))
                    {
                        var parentLoopNode = flow.Nodes.FirstOrDefault(n => n.Id == parentLoopNodeId);
                        if (parentLoopNode is not null)
                        {
                            CompleteSupportNode(parentLoopNode, logs, flowExecutionContext, onNodeCompleted, loopContinuationLog);
                        }
                    }
                }
                return (branchEndEdge?.Id, branchEndNext, null);

            case "forLoopNode":
                var (loopNext, loopLog) = ProcessForLoopNode(node, flow, flowExecutionContext, conditionalStates, loopStates);
                var loopEdge = string.IsNullOrWhiteSpace(loopNext) ? null : FindNextEdge(flow, node.Id, loopNext);
                CompleteSupportNode(node, logs, flowExecutionContext, onNodeCompleted, loopLog);
                return (loopEdge?.Id, loopNext, null);

            case "breakLoopNode":
                var (breakNext, breakLog, breakLoopNodeId, breakLoopLog) = ProcessBreakLoopNode(node, flow, flowExecutionContext, conditionalStates, loopStates);
                var breakEdge = string.IsNullOrWhiteSpace(breakNext) ? null : FindNextEdge(flow, node.Id, breakNext);
                var breakCaller = flowExecutionContext.CallerReferenceId;
                var breakLoopRef = flowExecutionContext.LoopReferenceId;
                var breakIter = flowExecutionContext.LoopIterationIndex;
                CompleteSupportNode(node, logs, flowExecutionContext, onNodeCompleted, breakLog,
                    callerReferenceId: breakCaller, loopReferenceId: breakLoopRef, loopIterationIndex: breakIter);
                if (breakLoopLog is not null && !string.IsNullOrWhiteSpace(breakLoopNodeId))
                {
                    var breakLoopNode = flow.Nodes.FirstOrDefault(n => n.Id == breakLoopNodeId);
                    if (breakLoopNode is not null)
                    {
                        CompleteSupportNode(breakLoopNode, logs, flowExecutionContext, onNodeCompleted, breakLoopLog);
                    }
                }
                return (breakEdge?.Id, breakNext, null);

            case "continueLoopNode":
                var (continueNext, continueLog) = ProcessContinueLoopNode(node, flow, flowExecutionContext, conditionalStates, loopStates);
                var continueEdge = string.IsNullOrWhiteSpace(continueNext) ? null : FindNextEdge(flow, node.Id, continueNext);
                var continueCaller = flowExecutionContext.CallerReferenceId;
                var continueLoopRef = flowExecutionContext.LoopReferenceId;
                var continueIter = flowExecutionContext.LoopIterationIndex;
                CompleteSupportNode(node, logs, flowExecutionContext, onNodeCompleted, continueLog,
                    callerReferenceId: continueCaller, loopReferenceId: continueLoopRef, loopIterationIndex: continueIter);
                return (continueEdge?.Id, continueNext, null);

            case "callAgentNode":
            case "blockNode":
                var subFlowStartLog = CreateSubFlowLog(node, flowExecutionContext);
                logs.Add(subFlowStartLog);
                ReactFlowDataModel? subFlow;
                string? subFlowNext;
                try
                {
                    (subFlow, subFlowNext) = await ProcessSubFlowNodeAsync(node, flow, flowExecutionContext, logs, conditionalStates, loopStates, executionStack, cancellationToken, subFlowStartLog);
                }
                catch (Exception ex)
                {
                    // A sub-flow that throws never reaches the completion path, so flip its
                    // caller log here; otherwise the Call Agent step still reads successful.
                    var failureStatus = logs.LastOrDefault(log => !log.IsSuccess)?.Outputs.GetValueOrDefault("Status");
                    subFlowStartLog.IsSuccess = false;
                    subFlowStartLog.Outputs["Status"] = ex is OperationCanceledException
                        ? "Sub-flow execution aborted."
                        : DescribeFailure(failureStatus, ex.Message);
                    onNodeCompleted?.Invoke(subFlowStartLog);
                    throw;
                }

                var subFlowEdge = string.IsNullOrWhiteSpace(subFlowNext) ? null : FindNextEdge(flow, node.Id, subFlowNext);
                return (subFlowEdge?.Id, subFlowNext, subFlow);

            default:
                throw new InvalidOperationException($"Unknown node type: {node.Type}");
        }
    }

    /// <summary>
    /// Finds the outgoing edge from <paramref name="sourceNodeId"/> to <paramref name="targetNodeId"/>.
    /// If <paramref name="targetNodeId"/> is null, returns the first eligible outgoing edge.
    /// Excludes loop-back edges and branch-return edges.
    /// </summary>
    private static ReactFlowEdgeModel? FindNextEdge(
        ReactFlowDataModel flow,
        string sourceNodeId,
        string? targetNodeId = null)
    {
        return flow.Edges.FirstOrDefault(e =>
            e.Source == sourceNodeId &&
            !string.Equals(e.Type, "loopBack", StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(e.SourceHandle, "branch-return", StringComparison.OrdinalIgnoreCase) &&
            (targetNodeId == null || e.Target == targetNodeId));
    }

    private static string? FindNextEdgeTarget(ReactFlowDataModel flow, string sourceNodeId)
    {
        return FindNextEdge(flow, sourceNodeId)?.Target;
    }

    /// <summary>
    /// Marks a non-executable (support) node as completed so consumers such as the local
    /// WebSocket progress bus can flip the node from running/spinner to success. The log
    /// is also added to the execution log list so it is included in the final job payload.
    /// </summary>
    private static void CompleteSupportNode(
        ReactFlowNodeModel node,
        List<NodeExecutionLog> logs,
        FlowExecutionContext flowExecutionContext,
        Action<NodeExecutionLog>? onNodeCompleted = null,
        NodeExecutionLog? resultLog = null,
        string? callerReferenceId = null,
        string? loopReferenceId = null,
        int? loopIterationIndex = null)
    {
        var log = resultLog ?? new NodeExecutionLog
        {
            NodeId = node.Id,
            NodeName = string.IsNullOrWhiteSpace(node.Data?.Label) ? node.Type : node.Data.Label,
            NodeUniqueName = string.IsNullOrWhiteSpace(node.Data?.Name) ? node.Type : node.Data.Name,
            IsSuccess = true,
            Duration = 0,
            Inputs = node.Data?.Inputs?.ToDictionary(i => i.Key, i => i.Value?.ToString() ?? string.Empty, StringComparer.OrdinalIgnoreCase)
                ?? new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase),
            Outputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        };

        // Ensure the log is stamped with the node's identity even when a caller provides a result log.
        log.NodeId = node.Id;
        log.NodeName = string.IsNullOrWhiteSpace(node.Data?.Label) ? node.Type : node.Data.Label;
        log.NodeUniqueName = string.IsNullOrWhiteSpace(node.Data?.Name) ? node.Type : node.Data.Name;

        // Generated support-node logs (trigger/plus/branchStart/merge/branchEnd) carry the active
        // runtime caller/loop context. Loop/branch result logs already stamp their own explicit
        // loop fields (see CreateLoopLog), so we do not clobber those.
        log.CallerReferenceId = callerReferenceId ?? flowExecutionContext.CallerReferenceId;
        log.LoopReferenceId = loopReferenceId ?? flowExecutionContext.LoopReferenceId;
        log.LoopIterationIndex = loopIterationIndex ?? flowExecutionContext.LoopIterationIndex;

        log.ExecutedAt = DateTimeOffset.UtcNow;
        logs.Add(log);
        onNodeCompleted?.Invoke(log);
    }

    private static NodeExecutionLog CreateSubFlowLog(
        ReactFlowNodeModel node,
        FlowExecutionContext flowExecutionContext)
    {
        return new NodeExecutionLog
        {
            NodeId = node.Id,
            NodeName = string.IsNullOrWhiteSpace(node.Data?.Label) ? node.Type : node.Data.Label,
            NodeUniqueName = string.IsNullOrWhiteSpace(node.Data?.Name) ? node.Type : node.Data.Name,
            IsSuccess = true,
            Duration = 0,
            Inputs = node.Data?.Inputs?.ToDictionary(i => i.Key, i => i.Value?.ToString() ?? string.Empty, StringComparer.OrdinalIgnoreCase)
                ?? new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase),
            Outputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase),
            CallerReferenceId = flowExecutionContext.CallerReferenceId,
            LoopReferenceId = flowExecutionContext.LoopReferenceId,
            LoopIterationIndex = flowExecutionContext.LoopIterationIndex,
            ExecutedAt = DateTimeOffset.UtcNow
        };
    }

    // Keeps a nested caller's already-prefixed failure text from being prefixed twice.
    private static string DescribeFailure(string? failureStatus, string fallback)
    {
        var message = failureStatus ?? fallback;
        return message.StartsWith("Node execution has failed:", StringComparison.Ordinal)
            ? message
            : $"Node execution has failed: {message}";
    }

    // Marks every sub-flow caller whose frame is still open when the run fails or aborts, so a
    // Call Agent step never keeps reading successful after its sub-flow stopped short.
    private static void MarkOpenSubFlowCallers(
        Stack<FlowExecutionFrame> executionStack,
        string status,
        Action<NodeExecutionLog>? onNodeCompleted)
    {
        foreach (var frame in executionStack)
        {
            var callerLog = frame.CallerLog;
            if (callerLog is null || !callerLog.IsSuccess)
            {
                continue;
            }

            callerLog.IsSuccess = false;
            callerLog.Outputs["Status"] = status;
            onNodeCompleted?.Invoke(callerLog);
        }
    }

    private async Task<(ReactFlowDataModel? SubFlow, string? NextNodeId)> ProcessSubFlowNodeAsync(
        ReactFlowNodeModel node,
        ReactFlowDataModel flow,
        FlowExecutionContext flowExecutionContext,
        List<NodeExecutionLog> logs,
        Dictionary<string, ConditionalBranchState> conditionalStates,
        Dictionary<string, LoopState> loopStates,
        Stack<FlowExecutionFrame> executionStack,
        CancellationToken cancellationToken,
        NodeExecutionLog callerLog)
    {
        if (_flowGraphProvider is null)
        {
            throw new NotSupportedException($"Sub-flow node type '{node.Type}' requires an IFlowGraphProvider.");
        }

        var selectedSubFlow = node.Type switch
        {
            "callAgentNode" => node.Data?.SelectedAgent ?? node.Data?.SelectedBlock,
            "blockNode" => node.Data?.SelectedBlock ?? node.Data?.SelectedAgent,
            _ => null
        };

        var flowVersionIdStr = selectedSubFlow?.ValueKind == JsonValueKind.Object
            ? GetJsonStringProperty(selectedSubFlow.Value, "id")
            : selectedSubFlow?.ToString();

        if (!TryParseFlowVersionId(flowVersionIdStr, out var flowVersionId))
        {
            throw new InvalidOperationException($"Sub-flow node '{node.Id}' has invalid flow version id format: '{flowVersionIdStr}'.");
        }

        var subFlow = await _flowGraphProvider.GetFlowGraphAsync(flowVersionId, cancellationToken);
        if (subFlow is null)
        {
            throw new InvalidOperationException($"Sub-flow graph not found for flow version id '{flowVersionId}'.");
        }

        var subFlowTrigger = subFlow.Nodes.FirstOrDefault(n => IsStartNodeType(n.Type));
        if (subFlowTrigger is null)
        {
            throw new InvalidOperationException($"Sub-flow '{flowVersionId}' has no trigger node.");
        }

        // Map caller-node inputs into the sub-flow execution context. We first seed the
        // trigger's declared inputs with their default values, then apply caller-provided
        // overrides. Any declared input that is required and has neither a default nor a
        // caller value fails the node with a clear message.
        var declaredTriggerInputs = ParseTriggerInputs(subFlow.InputOutputObject);
        var callerInputMap = node.Data?.Inputs
            ?.Where(i => !string.IsNullOrWhiteSpace(i.Key) && !i.Key.StartsWith('_'))
            .ToDictionary(i => i.Key, i => i.Value, StringComparer.OrdinalIgnoreCase)
            ?? new Dictionary<string, object?>(StringComparer.OrdinalIgnoreCase);
        var seededInputs = new Dictionary<string, (bool Existed, object? Value)>(StringComparer.OrdinalIgnoreCase);

        foreach (var declaredInput in declaredTriggerInputs)
        {
            var key = declaredInput.Name;

            if (callerInputMap.TryGetValue(key, out var callerValue) && callerValue is not null)
            {
                var resolvedValue = flowExecutionContext.ResolveTemplateObject(callerValue);
                SeedSubFlowInput(flowExecutionContext, seededInputs, key, resolvedValue);
                continue;
            }

            if (declaredInput.DefaultValue is not null)
            {
                var resolvedDefault = flowExecutionContext.ResolveTemplateObject(declaredInput.DefaultValue);
                SeedSubFlowInput(flowExecutionContext, seededInputs, key, resolvedDefault);
                continue;
            }

            if (declaredInput.Required)
            {
                throw new InvalidOperationException(
                    $"Sub-flow trigger input '{key}' is required but was not provided by caller node '{node.Id}'.");
            }
        }

        // Also apply any caller inputs that are not declared on the trigger, so ad-hoc
        // context variables passed by the caller are still available inside the sub-flow.
        foreach (var callerInput in callerInputMap)
        {
            if (declaredTriggerInputs.Any(i => string.Equals(i.Name, callerInput.Key, StringComparison.OrdinalIgnoreCase)))
            {
                continue;
            }

            var resolvedValue = flowExecutionContext.ResolveTemplateObject(callerInput.Value);
            SeedSubFlowInput(flowExecutionContext, seededInputs, callerInput.Key, resolvedValue);
        }

        var returnNodeId = FindNextEdgeTarget(flow, node.Id);
        var returnEdge = returnNodeId is null ? null : FindNextEdge(flow, node.Id, returnNodeId);

        var frame = new FlowExecutionFrame
        {
            Flow = flow,
            ReturnNodeId = returnNodeId ?? string.Empty,
            ReturnEdgeId = returnEdge?.Id,
            CallerNodeId = node.Id,
            CallerLog = callerLog,
            PreviousLoopReferenceId = flowExecutionContext.LoopReferenceId,
            PreviousLoopIterationIndex = flowExecutionContext.LoopIterationIndex,
            ConditionalStates = conditionalStates,
            LoopStates = loopStates,
            SubFlowConditionalStates = new Dictionary<string, ConditionalBranchState>(StringComparer.OrdinalIgnoreCase),
            SubFlowLoopStates = new Dictionary<string, LoopState>(StringComparer.OrdinalIgnoreCase),
            SeededInputs = seededInputs
        };
        executionStack.Push(frame);

        // The sub-flow's nodes are attributed to the caller node (block/callAgent) that
        // invoked them until this frame pops. Restored on pop in the main execution loop.
        flowExecutionContext.CallerReferenceId = node.Id;

        return (subFlow, subFlowTrigger.Id);
    }

    private static void SeedSubFlowInput(
        FlowExecutionContext flowExecutionContext,
        Dictionary<string, (bool Existed, object? Value)> seededInputs,
        string key,
        object? value)
    {
        if (!seededInputs.ContainsKey(key))
        {
            seededInputs[key] = flowExecutionContext.TryGet(key, out var existing)
                ? (true, existing)
                : (false, null);
        }

        flowExecutionContext.Set(key, value);
    }

    private static void RestoreSubFlowInputs(
        FlowExecutionContext flowExecutionContext,
        Dictionary<string, (bool Existed, object? Value)> seededInputs)
    {
        foreach (var (key, (existed, value)) in seededInputs)
        {
            if (existed)
            {
                flowExecutionContext.Set(key, value);
            }
            else
            {
                flowExecutionContext.Remove(key);
            }
        }
    }

    private static bool TryParseFlowVersionId(string? raw, out Guid flowVersionId)
    {
        flowVersionId = Guid.Empty;

        if (string.IsNullOrWhiteSpace(raw))
        {
            return false;
        }

        var trimmed = raw.Trim();

        // Legacy format stored by the backend normalization: "flowId,flowVersionId"
        var segments = trimmed.Split(',');
        if (segments.Length >= 1 && Guid.TryParse(segments[0].Trim(), out var legacyId))
        {
            flowVersionId = legacyId;
            return true;
        }

        return false;
    }

    private static string? GetJsonStringProperty(JsonElement element, string propertyName)
    {
        if (element.TryGetProperty(propertyName, out var property) && property.ValueKind == JsonValueKind.String)
        {
            return property.GetString();
        }

        return null;
    }

    private static readonly JsonSerializerOptions s_caseInsensitiveConditionOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        Converters = { new JsonStringEnumConverter(JsonNamingPolicy.CamelCase, allowIntegerValues: true) }
    };

    private Task<(string? NextNodeId, NodeExecutionLog Log)> ProcessBranchNode1Async(
        ReactFlowNodeModel node,
        ReactFlowDataModel flow,
        FlowExecutionContext flowExecutionContext,
        CancellationToken cancellationToken)
    {
        var conditionsInput = node.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, "Conditions", StringComparison.OrdinalIgnoreCase));

        if (conditionsInput?.Value is null)
        {
            var passthroughLog = CreateBranchLog(node, null, null);
            return Task.FromResult((FindNextEdgeTarget(flow, node.Id), passthroughLog));
        }

        string? rawConditionsJson = conditionsInput.Value is JsonElement rawElement ? rawElement.GetRawText() : null;
        var conditionGroups = ResolveConditionGroups(conditionsInput.Value, flowExecutionContext);

        if (conditionGroups is null || conditionGroups.Count == 0)
        {
            var passthroughLog = CreateBranchLog(node, null, rawConditionsJson);
            return Task.FromResult((FindNextEdgeTarget(flow, node.Id), passthroughLog));
        }

        var isTrue = ConditionEvaluator.Evaluate(conditionGroups);
        var resolvedConditionsJson = JsonSerializer.Serialize(conditionGroups, s_caseInsensitiveConditionOptions);

        var log = CreateBranchLog(node, isTrue, rawConditionsJson ?? resolvedConditionsJson, resolvedConditionsJson);

        if (isTrue)
        {
            return Task.FromResult((FindNextEdgeTarget(flow, node.Id), log));
        }

        return Task.FromResult<(string? NextNodeId, NodeExecutionLog Log)>((null, log));
    }

    private static NodeExecutionLog CreateBranchLog(
        ReactFlowNodeModel node,
        bool? conditionResult,
        string? rawConditions,
        string? resolvedConditions = null)
    {
        var outputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (conditionResult.HasValue)
        {
            outputs["BranchMatched"] = conditionResult.Value.ToString();
        }
        if (!string.IsNullOrWhiteSpace(resolvedConditions))
        {
            outputs["ResolvedConditions"] = resolvedConditions;
        }

        return new NodeExecutionLog
        {
            NodeId = node.Id,
            NodeName = string.IsNullOrWhiteSpace(node.Data?.Label) ? node.Type : node.Data.Label,
            NodeUniqueName = string.IsNullOrWhiteSpace(node.Data?.Name) ? node.Type : node.Data.Name,
            IsSuccess = true,
            Duration = 0,
            Inputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
            {
                ["Conditions"] = rawConditions ?? JsonSerializer.Serialize(node.Data?.Inputs?.FirstOrDefault(i =>
                    string.Equals(i.Key, "Conditions", StringComparison.OrdinalIgnoreCase))?.Value)
            },
            Outputs = outputs
        };
    }


    private async Task<string?> ProcessExecutableNodeAsync(
        ReactFlowNodeModel node,
        ReactFlowDataModel flow,
        FlowExecutionContext flowExecutionContext,
        List<NodeExecutionLog> logs,
        CancellationToken cancellationToken,
        Action<NodeExecutionLog>? onNodeCompleted = null)
    {
        var result = await _nodeProcessor.ExecuteAsync(node, flowExecutionContext, cancellationToken);

        if (result.NodeLog is not null)
        {
            result.NodeLog.ExecutedAt = DateTimeOffset.UtcNow;
            logs.Add(result.NodeLog);
        }

        // Report per-node completion immediately so consumers (e.g. the local WS progress
        // bus) can flip a node from running/spinner to success/failed as soon as it finishes,
        // rather than waiting for the entire flow to complete.
        if (result.NodeLog is not null)
        {
            onNodeCompleted?.Invoke(result.NodeLog);
        }

        if (!result.IsSuccess)
        {
            throw new InvalidOperationException($"Node execution failed for node '{node.Id}'.");
        }

        foreach (var output in result.OutputValues)
        {
            flowExecutionContext.Set(output.Key, output.Value);
        }

        if (string.Equals(node.Type, "aiNode", StringComparison.OrdinalIgnoreCase) &&
            flowExecutionContext.TryGet<string>("TriggeredBy", out var triggeredBy) &&
            string.Equals(triggeredBy, "chat", StringComparison.OrdinalIgnoreCase))
        {
            if (result.OutputValues.Values.FirstOrDefault() is { } firstOutput)
            {
                flowExecutionContext.Set("_ChatLLMResult", firstOutput);
            }
        }

        return FindNextEdgeTarget(flow, node.Id);
    }

    private (string? NextNodeId, NodeExecutionLog Log) ProcessConditionalNode(
        ReactFlowNodeModel node,
        ReactFlowDataModel flow,
        FlowExecutionContext flowExecutionContext,
        Dictionary<string, ConditionalBranchState> conditionalStates)
    {
        if (!conditionalStates.TryGetValue(node.Id, out var state))
        {
            var mergeNodeId = node.Data.MergeBranchesNodeId;
            if (string.IsNullOrWhiteSpace(mergeNodeId))
            {
                throw new InvalidOperationException($"Conditional node '{node.Id}' is missing merge node id.");
            }

            var conditionalMode = GetConditionalMode(node);
            var allBranches = ResolveConditionalBranches(node, flow, mergeNodeId);
            var branchStartNodes = allBranches
                .Select(b => flow.Nodes.FirstOrDefault(n => n.Id == b))
                .Where(n => n is not null)
                .ToList();

            // Evaluate each case branch in order and record the result so the router log is
            // useful for debugging.
            string? defaultBranchId = null;
            var matchingBranchIds = new List<string>();
            var branchEvaluations = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (var branchNode in branchStartNodes)
            {
                var branchId = branchNode!.Id;
                var isDefault = string.Equals(branchNode.Data.Name, "DefaultBranch", StringComparison.OrdinalIgnoreCase);
                if (isDefault)
                {
                    defaultBranchId ??= branchId;
                    branchEvaluations[branchId] = "default";
                    continue;
                }

                var matched = EvaluateBranchConditions(branchNode, flowExecutionContext);
                branchEvaluations[branchId] = matched.ToString();
                if (matched)
                {
                    matchingBranchIds.Add(branchId);
                }
            }

            // Determine which branches to execute based on the configured mode.
            // SwitchCase: first matching case branch, or the default if none matched.
            // NestedIfElse: every matching case branch in order, plus the default branch
            // regardless of whether any case matched.
            var selectedBranches = new Queue<string>();
            var isNestedIfElse = string.Equals(conditionalMode, "NestedIfElse", StringComparison.OrdinalIgnoreCase);
            if (matchingBranchIds.Count > 0)
            {
                foreach (var branchId in matchingBranchIds)
                {
                    selectedBranches.Enqueue(branchId);
                    if (!isNestedIfElse)
                    {
                        break;
                    }
                }
            }

            if (isNestedIfElse && !string.IsNullOrWhiteSpace(defaultBranchId))
            {
                selectedBranches.Enqueue(defaultBranchId);
            }
            else if (matchingBranchIds.Count == 0 && !string.IsNullOrWhiteSpace(defaultBranchId))
            {
                selectedBranches.Enqueue(defaultBranchId);
            }

            var selectedBranchId = selectedBranches.Count > 0 ? selectedBranches.Peek() : null;
            var conditionalModeForLog = string.IsNullOrWhiteSpace(conditionalMode) ? "SwitchCase" : conditionalMode;

            state = new ConditionalBranchState
            {
                Id = node.Id,
                MergeBranchesNodeId = mergeNodeId,
                ConditionalMode = conditionalModeForLog,
                SelectedBranchId = selectedBranchId,
                BranchEvaluations = branchEvaluations,
                RemainingBranches = selectedBranches
            };
            conditionalStates[node.Id] = state;
        }

        var routerLog = CreateRouterLog(node, state);

        if (state.RemainingBranches.Count == 0)
        {
            conditionalStates.Remove(node.Id);
            return (state.MergeBranchesNodeId, routerLog);
        }

        state.ExecutedBranchesCount++;
        var nextNodeId = state.RemainingBranches.Dequeue();
        return (nextNodeId, routerLog);
    }

    private static string GetConditionalMode(ReactFlowNodeModel node)
    {
        var modeInput = node.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, "ConditionalMode", StringComparison.OrdinalIgnoreCase));
        if (modeInput?.Value is null)
        {
            return "SwitchCase";
        }

        if (modeInput.Value is JsonElement jsonElement)
        {
            return jsonElement.ValueKind == JsonValueKind.String
                ? jsonElement.GetString() ?? "SwitchCase"
                : jsonElement.ToString() ?? "SwitchCase";
        }

        return modeInput.Value.ToString() ?? "SwitchCase";
    }

    private static NodeExecutionLog CreateRouterLog(ReactFlowNodeModel node, ConditionalBranchState state)
    {
        var outputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["SelectedBranchId"] = state.SelectedBranchId ?? "none",
            ["ExecutedBranchesCount"] = state.ExecutedBranchesCount.ToString()
        };

        foreach (var evaluation in state.BranchEvaluations)
        {
            outputs[$"Branch_{evaluation.Key}_Matched"] = evaluation.Value;
        }

        return new NodeExecutionLog
        {
            NodeId = node.Id,
            NodeName = string.IsNullOrWhiteSpace(node.Data?.Label) ? node.Type : node.Data.Label,
            NodeUniqueName = string.IsNullOrWhiteSpace(node.Data?.Name) ? node.Type : node.Data.Name,
            IsSuccess = true,
            Duration = 0,
            Inputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
            {
                ["ConditionalMode"] = state.ConditionalMode
            },
            Outputs = outputs
        };
    }

    private static bool EvaluateBranchConditions(ReactFlowNodeModel branchNode, FlowExecutionContext context)
    {
        var conditionsInput = branchNode.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, "Conditions", StringComparison.OrdinalIgnoreCase));

        if (conditionsInput?.Value is null)
        {
            return false;
        }

        List<List<ResolvedConditionModel>>? conditionGroups = null;

        if (conditionsInput.Value is JsonElement jsonElement)
        {
            conditionGroups = JsonSerializer.Deserialize<List<List<ResolvedConditionModel>>>(jsonElement.GetRawText(), s_caseInsensitiveConditionOptions);
        }
        else if (conditionsInput.Value is List<List<ResolvedConditionModel>> typedGroups)
        {
            conditionGroups = typedGroups;
        }

        if (conditionGroups is null || conditionGroups.Count == 0)
        {
            return false;
        }

        foreach (var group in conditionGroups)
        {
            foreach (var condition in group)
            {
                var rawFirst = condition.FirstValue?.ToString();
                var rawSecond = condition.SecondValue?.ToString();

                condition.FirstValue = context.ResolveTemplateObject(condition.FirstValue);
                condition.SecondValue = context.ResolveTemplateObject(condition.SecondValue);

                if (condition.FirstValue is string s1 && rawFirst is not null && !rawFirst.Trim().StartsWith("{{"))
                    condition.FirstValue = InferType(s1);

                if (condition.SecondValue is string s2 && rawSecond is not null && !rawSecond.Trim().StartsWith("{{"))
                    condition.SecondValue = InferType(s2);
            }
        }

        return ConditionEvaluator.Evaluate(conditionGroups);
    }

    private (string? NextNodeId, NodeExecutionLog? LoopLog) ProcessBranchEndNode(
        ReactFlowNodeModel node,
        ReactFlowDataModel flow,
        FlowExecutionContext flowExecutionContext,
        Dictionary<string, ConditionalBranchState> conditionalStates,
        Dictionary<string, LoopState> loopStates)
    {
        var parentNodeId = node.Data.CustomParentId;
        if (string.IsNullOrWhiteSpace(parentNodeId))
        {
            return (FindNextEdgeTarget(flow, node.Id), null);
        }

        var parentNode = flow.Nodes.FirstOrDefault(n => n.Id == parentNodeId)
            ?? throw new InvalidOperationException($"Parent node '{parentNodeId}' not found for branch end node '{node.Id}'.");

        if (string.Equals(parentNode.Type, "conditionalNode", StringComparison.OrdinalIgnoreCase))
        {
            if (!conditionalStates.TryGetValue(parentNodeId, out var conditionalState))
            {
                throw new InvalidOperationException($"Conditional state was not found for node '{parentNodeId}'.");
            }

            if (conditionalState.RemainingBranches.Count > 0)
            {
                conditionalState.ExecutedBranchesCount++;
                return (conditionalState.RemainingBranches.Dequeue(), null);
            }

            conditionalStates.Remove(parentNodeId);
            return (conditionalState.MergeBranchesNodeId, null);
        }

        if (string.Equals(parentNode.Type, "forLoopNode", StringComparison.OrdinalIgnoreCase))
        {
            if (!loopStates.TryGetValue(parentNodeId, out var loopState))
            {
                throw new InvalidOperationException($"Loop state was not found for node '{parentNodeId}'.");
            }

            if (string.Equals(loopState.LoopType, "ForEachLoop", StringComparison.OrdinalIgnoreCase))
            {
                loopState.CurrentIndex++;
                if (loopState.CurrentIndex < loopState.TotalCount)
                {
                    if (TryResolveForEachList(flowExecutionContext, loopState.ListVariableName, out var list))
                    {
                        var typedList = list.Cast<object?>().ToList();
                        if (loopState.CurrentIndex < typedList.Count)
                        {
                            var item = typedList[loopState.CurrentIndex];
                            if (!string.IsNullOrWhiteSpace(loopState.ItemVariableName))
                                flowExecutionContext.Set(loopState.ItemVariableName, item);
                            if (!string.IsNullOrWhiteSpace(loopState.ItemIndexVariableName))
                                flowExecutionContext.Set(loopState.ItemIndexVariableName, loopState.CurrentIndex);
                        }
                    }
                    SetLoopContext(flowExecutionContext, parentNodeId, loopState.CurrentIndex);
                    return (loopState.LoopBodyStartNodeId, CreateLoopLog(parentNode, loopState, "continue", true));
                }

                loopState.IsCompleted = true;
                return (loopState.MergeBranchesNodeId, CreateLoopLog(parentNode, loopState, "exit", false));
            }

            loopState.CurrentIteration++;
            if (loopState.CurrentIteration > _maxLoopIterations)
            {
                throw new InvalidOperationException($"Loop node '{parentNodeId}' exceeded maximum allowed iterations of {_maxLoopIterations}.");
            }

            // While-loop (ConditionalLoop) semantics: re-evaluate the configured condition
            // against the live context after each pass through the body. Exit the loop when
            // the condition becomes false (or is missing/empty).
            if (EvaluateLoopCondition(parentNode, flowExecutionContext))
            {
                SetLoopContext(flowExecutionContext, parentNodeId, loopState.CurrentIteration);
                return (loopState.LoopBodyStartNodeId, CreateLoopLog(parentNode, loopState, "continue", true));
            }

            loopState.IsCompleted = true;
            return (loopState.MergeBranchesNodeId, CreateLoopLog(parentNode, loopState, "exit", false));
        }

        return (FindNextEdgeTarget(flow, node.Id), null);
    }

    private (string NextNodeId, NodeExecutionLog NodeLog, string? LoopNodeId, NodeExecutionLog? LoopLog) ProcessBreakLoopNode(
        ReactFlowNodeModel node,
        ReactFlowDataModel flow,
        FlowExecutionContext flowExecutionContext,
        Dictionary<string, ConditionalBranchState> conditionalStates,
        Dictionary<string, LoopState> loopStates)
    {
        var loopId = flowExecutionContext.LoopReferenceId;
        if (string.IsNullOrWhiteSpace(loopId) || !loopStates.TryGetValue(loopId, out var loopState))
        {
            throw new InvalidOperationException($"Break node '{node.Id}' must be placed inside a loop body.");
        }

        var loopNode = flow.Nodes.FirstOrDefault(n => n.Id == loopId)
            ?? throw new InvalidOperationException($"Loop node '{loopId}' not found for break node '{node.Id}'.");
        if (string.IsNullOrWhiteSpace(loopState.MergeBranchesNodeId))
        {
            throw new InvalidOperationException($"Loop node '{loopId}' is missing merge node id.");
        }

        // Empty conditions mean "always break", mirroring a bare `break;`. Otherwise break
        // out only while the conditions hold (`if (cond) break;`) and fall through to the
        // next body node when they do not.
        var conditionsValue = node.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, "Conditions", StringComparison.OrdinalIgnoreCase))?.Value;
        var conditionGroups = conditionsValue is null
            ? null
            : ResolveConditionGroups(conditionsValue, flowExecutionContext);
        if (conditionGroups is not null && conditionGroups.Count > 0
            && !ConditionEvaluator.Evaluate(conditionGroups))
        {
            var branchEndId = flow.Nodes
                .Where(n => string.Equals(n.Type, "branchEndNode", StringComparison.OrdinalIgnoreCase)
                    && string.Equals(n.Data?.CustomParentId, loopId, StringComparison.OrdinalIgnoreCase))
                .Select(n => n.Id)
                .FirstOrDefault();
            return (FindNextEdgeTarget(flow, node.Id) ?? branchEndId ?? loopState.MergeBranchesNodeId,
                CreateBreakContinueLog(node, "passthrough", conditionsMet: false), null, null);
        }

        DiscardBranchStatesOpenedInsideLoop(loopState, conditionalStates);
        loopState.IsCompleted = true;
        var nodeLog = conditionGroups is null || conditionGroups.Count == 0
            ? CreateBreakContinueLog(node, "break")
            : CreateBreakContinueLog(node, "break", conditionsMet: true);
        var loopLog = CreateLoopLog(loopNode, loopState, "exit", false);
        return (loopState.MergeBranchesNodeId, nodeLog, loopId, loopLog);
    }

    private (string NextNodeId, NodeExecutionLog NodeLog) ProcessContinueLoopNode(
        ReactFlowNodeModel node,
        ReactFlowDataModel flow,
        FlowExecutionContext flowExecutionContext,
        Dictionary<string, ConditionalBranchState> conditionalStates,
        Dictionary<string, LoopState> loopStates)
    {
        var loopId = flowExecutionContext.LoopReferenceId;
        if (string.IsNullOrWhiteSpace(loopId) || !loopStates.TryGetValue(loopId, out var loopState))
        {
            throw new InvalidOperationException($"Continue node '{node.Id}' must be placed inside a loop body.");
        }

        var branchEndId = flow.Nodes
            .Where(n => string.Equals(n.Type, "branchEndNode", StringComparison.OrdinalIgnoreCase)
                && string.Equals(n.Data?.CustomParentId, loopId, StringComparison.OrdinalIgnoreCase))
            .Select(n => n.Id)
            .FirstOrDefault();
        if (string.IsNullOrWhiteSpace(branchEndId))
        {
            throw new InvalidOperationException($"Loop node '{loopId}' has no branch end node for continue node '{node.Id}'.");
        }

        // Empty conditions mean "always skip the rest of the iteration", mirroring a
        // bare `continue;`. Otherwise skip only while the conditions hold (`if (cond) continue;`)
        // and fall through to the next body node when they do not.
        var conditionsValue = node.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, "Conditions", StringComparison.OrdinalIgnoreCase))?.Value;
        var conditionGroups = conditionsValue is null
            ? null
            : ResolveConditionGroups(conditionsValue, flowExecutionContext);
        if (conditionGroups is null || conditionGroups.Count == 0)
        {
            DiscardBranchStatesOpenedInsideLoop(loopState, conditionalStates);
            return (branchEndId, CreateBreakContinueLog(node, "continue"));
        }

        if (ConditionEvaluator.Evaluate(conditionGroups))
        {
            DiscardBranchStatesOpenedInsideLoop(loopState, conditionalStates);
            return (branchEndId, CreateBreakContinueLog(node, "continue", conditionsMet: true));
        }

        return (FindNextEdgeTarget(flow, node.Id) ?? branchEndId,
            CreateBreakContinueLog(node, "passthrough", conditionsMet: false));
    }

    private static NodeExecutionLog CreateBreakContinueLog(ReactFlowNodeModel node, string action, bool? conditionsMet = null)
    {
        var outputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["Action"] = action,
        };
        if (conditionsMet.HasValue)
        {
            outputs["ConditionsResult"] = conditionsMet.Value ? "True" : "False";
        }

        return new NodeExecutionLog
        {
            NodeId = node.Id,
            NodeName = string.IsNullOrWhiteSpace(node.Data?.Label) ? node.Type : node.Data.Label,
            NodeUniqueName = string.IsNullOrWhiteSpace(node.Data?.Name) ? node.Type : node.Data.Name,
            IsSuccess = true,
            Duration = 0,
            Inputs = node.Data?.Inputs?.ToDictionary(i => i.Key, i => i.Value?.ToString() ?? string.Empty, StringComparer.OrdinalIgnoreCase)
                ?? new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase),
            Outputs = outputs
        };
    }

    // IMPORTANT NOTE: break/continue jump past the branch ends of every router opened inside the
    // loop body, so their state has to be dropped or the next iteration reuses the previous
    // branch selection instead of re-evaluating its conditions.
    private static void DiscardBranchStatesOpenedInsideLoop(
        LoopState loopState,
        Dictionary<string, ConditionalBranchState> conditionalStates)
    {
        foreach (var stateId in conditionalStates.Keys
            .Where(id => !loopState.EnclosingConditionalStateIds.Contains(id))
            .ToList())
        {
            conditionalStates.Remove(stateId);
        }
    }

    private (string NextNodeId, NodeExecutionLog LoopLog) ProcessForLoopNode(
        ReactFlowNodeModel node,
        ReactFlowDataModel flow,
        FlowExecutionContext flowExecutionContext,
        Dictionary<string, ConditionalBranchState> conditionalStates,
        Dictionary<string, LoopState> loopStates)
    {
        if (loopStates.TryGetValue(node.Id, out var existing))
        {
            // Already initialized: only re-enter the body if the loop has not been closed.
            var iter = existing.LoopType.Equals("ForEachLoop", StringComparison.OrdinalIgnoreCase)
                ? existing.CurrentIndex
                : existing.CurrentIteration;
            SetLoopContext(flowExecutionContext, node.Id, iter);
            return (existing.LoopBodyStartNodeId, CreateLoopLog(node, existing, "continue", true));
        }

        var mergeNodeId = node.Data.MergeBranchesNodeId;
        if (string.IsNullOrWhiteSpace(mergeNodeId))
        {
            throw new InvalidOperationException($"For loop node '{node.Id}' is missing merge node id.");
        }

        var bodyStartNodeId = ResolveLoopBodyStartNodeId(node, flow, mergeNodeId);

        var loopType = node.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, "LoopType", StringComparison.OrdinalIgnoreCase))?.Value?.ToString() ?? "ConditionalLoop";

        var enclosingConditionalStateIds =
            new HashSet<string>(conditionalStates.Keys, StringComparer.OrdinalIgnoreCase);

        if (string.Equals(loopType, "ForEachLoop", StringComparison.OrdinalIgnoreCase))
        {
            var listVarName = node.Data?.Inputs?.FirstOrDefault(i =>
                string.Equals(i.Key, "ListVariableName", StringComparison.OrdinalIgnoreCase))?.Value?.ToString() ?? string.Empty;

            // ItemVariableName / ItemIndexVariableName are declared on the loop node's
            // outputs (each output.Value.Value holds the variable alias, e.g. "CurrentItem").
            var itemVarName = GetLoopOutputAlias(node, "ItemVariableName");
            var indexVarName = GetLoopOutputAlias(node, "ItemIndexVariableName");

            var totalCount = 0;
            if (TryResolveForEachList(flowExecutionContext, listVarName, out var enumerable))
            {
                var list = enumerable.Cast<object?>().ToList();
                totalCount = list.Count;

                if (totalCount > 0)
                {
                    if (!string.IsNullOrWhiteSpace(itemVarName))
                        flowExecutionContext.Set(itemVarName, list[0]);
                    if (!string.IsNullOrWhiteSpace(indexVarName))
                        flowExecutionContext.Set(indexVarName, 0);
                }
            }

            var forEachState = new LoopState
            {
                Id = node.Id,
                LoopType = "ForEachLoop",
                MergeBranchesNodeId = mergeNodeId,
                LoopBodyStartNodeId = bodyStartNodeId,
                CurrentIteration = 0,
                CurrentIndex = 0,
                TotalCount = totalCount,
                ListVariableName = listVarName,
                ItemVariableName = itemVarName,
                ItemIndexVariableName = indexVarName,
                PreviousLoopReferenceId = flowExecutionContext.LoopReferenceId,
                PreviousLoopIterationIndex = flowExecutionContext.LoopIterationIndex,
                EnclosingConditionalStateIds = enclosingConditionalStateIds
            };
            loopStates[node.Id] = forEachState;

            // Nothing to iterate over: skip the loop entirely.
            if (totalCount == 0)
            {
                forEachState.IsCompleted = true;
                return (mergeNodeId, CreateLoopLog(node, forEachState, "skip", false));
            }

            SetLoopContext(flowExecutionContext, node.Id, forEachState.CurrentIndex);
            return (bodyStartNodeId, CreateLoopLog(node, forEachState, "enter", true));
        }

        // ConditionalLoop (while mode): the body runs while the configured condition
        // evaluates to true. The condition is re-evaluated against the live context on every
        // iteration (both on entry and when the loop body completes), matching the legacy
        // executor. There is no fixed iteration count — _maxLoopIterations is only a runaway
        // safety guard.
        var conditionMet = EvaluateLoopCondition(node, flowExecutionContext);

        var whileState = new LoopState
        {
            Id = node.Id,
            LoopType = "ConditionalLoop",
            MergeBranchesNodeId = mergeNodeId,
            LoopBodyStartNodeId = bodyStartNodeId,
            CurrentIteration = 0,
            PreviousLoopReferenceId = flowExecutionContext.LoopReferenceId,
            PreviousLoopIterationIndex = flowExecutionContext.LoopIterationIndex,
            EnclosingConditionalStateIds = enclosingConditionalStateIds
        };
        loopStates[node.Id] = whileState;

        if (!conditionMet)
        {
            whileState.IsCompleted = true;
            return (mergeNodeId, CreateLoopLog(node, whileState, "skip", false));
        }

        SetLoopContext(flowExecutionContext, node.Id, whileState.CurrentIteration);
        return (bodyStartNodeId, CreateLoopLog(node, whileState, "enter", true));
    }

    /// <summary>
    /// Builds a support-node log for a loop node that carries explicit iteration metadata.
    /// The frontend uses LoopStatus, IterationIndex, TotalCount, and ConditionsResult to
    /// reconstruct loop context without relying solely on log order.
    /// </summary>
    private static NodeExecutionLog CreateLoopLog(
        ReactFlowNodeModel node,
        LoopState loopState,
        string loopStatus,
        bool conditionResult)
    {
        var outputs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["LoopStatus"] = loopStatus,
            ["LoopType"] = loopState.LoopType,
            ["IterationIndex"] = loopState.CurrentIndex.ToString(),
            ["CurrentIteration"] = loopState.CurrentIteration.ToString(),
            ["ConditionsResult"] = conditionResult ? "True" : "False",
        };

        if (loopState.TotalCount > 0)
        {
            outputs["TotalCount"] = loopState.TotalCount.ToString();
        }

        return new NodeExecutionLog
        {
            NodeId = node.Id,
            NodeName = string.IsNullOrWhiteSpace(node.Data?.Label) ? node.Type : node.Data.Label,
            NodeUniqueName = node.Data?.Name ?? node.Type,
            IsSuccess = true,
            Duration = 0,
            Inputs = node.Data?.Inputs?.ToDictionary(i => i.Key, i => i.Value?.ToString() ?? string.Empty, StringComparer.OrdinalIgnoreCase)
                ?? new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase),
            Outputs = outputs,
            // The loop node's own log is attributed to the loop itself.
            LoopReferenceId = node.Id,
            LoopIterationIndex = loopState.LoopType.Equals("ForEachLoop", StringComparison.OrdinalIgnoreCase)
                ? loopState.CurrentIndex
                : loopState.CurrentIteration,
        };
    }

    /// <summary>
    /// Sets the active loop context on the execution context so nodes executing inside a loop
    /// body are attributed to the innermost active loop and its current zero-based iteration.
    /// </summary>
    private static void SetLoopContext(FlowExecutionContext ctx, string loopReferenceId, int iterationIndex)
    {
        ctx.LoopReferenceId = loopReferenceId;
        ctx.LoopIterationIndex = iterationIndex;
    }

    /// <summary>
    /// Clears the active loop context (loop exited/skipped) so downstream nodes are no longer
    /// attributed to a loop.
    /// </summary>
    private static void ClearLoopContext(FlowExecutionContext ctx)
    {
        ctx.LoopReferenceId = string.Empty;
        ctx.LoopIterationIndex = -1;
    }

    /// <summary>
    /// Reads the raw condition groups declared on a ConditionalLoop node's "Conditions" input and
    /// evaluates them against the live execution context. The raw input is re-read on every call so
    /// template placeholders are re-resolved against the latest context each iteration (matching the
    /// legacy executor). Non-template literal strings are type-inferred so numeric, boolean, and date
    /// comparisons behave correctly. Returns false when the input is absent, empty, or malformed.
    /// </summary>
    private static bool EvaluateLoopCondition(
        ReactFlowNodeModel node,
        FlowExecutionContext flowExecutionContext)
    {
        var conditionsInput = node.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, "Conditions", StringComparison.OrdinalIgnoreCase));

        if (conditionsInput?.Value is null)
        {
            return false;
        }

        List<List<ResolvedConditionModel>>? conditionGroups;
        try
        {
            conditionGroups = ResolveConditionGroups(conditionsInput.Value, flowExecutionContext);
        }
        catch
        {
            return false;
        }

        if (conditionGroups is null || conditionGroups.Count == 0)
        {
            return false;
        }

        return ConditionEvaluator.Evaluate(conditionGroups);
    }

    /// <summary>
    /// Deserializes a "Conditions" input into condition groups and resolves template
    /// placeholders against the live context. Non-template literal strings are type-inferred
    /// so numeric, boolean, and date comparisons behave like the legacy executor.
    /// Returns null when the input is absent or empty.
    /// </summary>
    private static List<List<ResolvedConditionModel>>? ResolveConditionGroups(
        object? rawValue,
        FlowExecutionContext flowExecutionContext)
    {
        List<List<ResolvedConditionModel>>? conditionGroups = null;

        if (rawValue is JsonElement jsonElement)
        {
            conditionGroups = JsonSerializer.Deserialize<List<List<ResolvedConditionModel>>>(
                jsonElement.GetRawText(), s_caseInsensitiveConditionOptions);
        }
        else if (rawValue is List<List<ResolvedConditionModel>> typedGroups)
        {
            conditionGroups = typedGroups;
        }

        if (conditionGroups is null || conditionGroups.Count == 0)
        {
            return null;
        }

        // Build a parallel resolved list instead of mutating the models in place: the node
        // inputs live on the shared flow graph and are re-evaluated every iteration, so
        // writing resolved values back would pin template placeholders such as
        // {{CurrentItem}} to their first-iteration value for all later iterations.
        var resolvedGroups = new List<List<ResolvedConditionModel>>();
        foreach (var group in conditionGroups)
        {
            var resolvedGroup = new List<ResolvedConditionModel>();
            if (group is not null)
            {
                foreach (var condition in group)
                {
                    if (condition is null)
                    {
                        resolvedGroup.Add(null!);
                        continue;
                    }

                    var rawFirst = condition.FirstValue?.ToString();
                    var rawSecond = condition.SecondValue?.ToString();

                    var resolvedFirst = flowExecutionContext.ResolveTemplateObject(condition.FirstValue);
                    var resolvedSecond = flowExecutionContext.ResolveTemplateObject(condition.SecondValue);

                    if (resolvedFirst is string s1 && rawFirst is not null && !rawFirst.Trim().StartsWith("{{"))
                        resolvedFirst = InferType(s1);

                    if (resolvedSecond is string s2 && rawSecond is not null && !rawSecond.Trim().StartsWith("{{"))
                        resolvedSecond = InferType(s2);

                    resolvedGroup.Add(new ResolvedConditionModel
                    {
                        FirstValue = resolvedFirst,
                        ComparisonOperator = condition.ComparisonOperator,
                        SecondValue = resolvedSecond,
                    });
                }
            }
            resolvedGroups.Add(resolvedGroup);
        }

        return resolvedGroups;
    }

    /// <summary>
    /// Reads a loop output variable alias from the loop node's declared outputs. The frontend
    /// stores variable aliases such as ItemVariableName/ItemIndexVariableName on the loop node's
    /// outputs collection, where the alias is carried by each output's Value.Value (e.g. "CurrentItem").
    /// Falls back to the output key itself when the value is empty.
    /// </summary>
    private static string GetLoopOutputAlias(ReactFlowNodeModel node, string outputKey)
    {
        var output = node.Data?.Outputs?.FirstOrDefault(o =>
            string.Equals(o.Key, outputKey, StringComparison.OrdinalIgnoreCase));

        var alias = output?.Value?.Value?.Replace("{{", string.Empty).Replace("}}", string.Empty).Trim();
        return string.IsNullOrWhiteSpace(alias) ? output?.Key ?? string.Empty : alias;
    }

    private static IReadOnlyList<string> ResolveConditionalBranches(
        ReactFlowNodeModel conditionalNode,
        ReactFlowDataModel flow,
        string mergeNodeId)
    {
        var branchesFromNodeData = conditionalNode.Data.Branches
            ?.Where(b => !string.IsNullOrWhiteSpace(b) && !string.Equals(b, mergeNodeId, StringComparison.OrdinalIgnoreCase))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToList();

        if (branchesFromNodeData is { Count: > 0 })
        {
            return branchesFromNodeData;
        }

        return flow.Edges
            .Where(e => e.Source == conditionalNode.Id && !string.Equals(e.Target, mergeNodeId, StringComparison.OrdinalIgnoreCase))
            .Select(e => e.Target)
            .Where(target => !string.IsNullOrWhiteSpace(target))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToList();
    }

    private static string ResolveLoopBodyStartNodeId(
        ReactFlowNodeModel loopNode,
        ReactFlowDataModel flow,
        string mergeNodeId)
    {
        var edge = flow.Edges.FirstOrDefault(e =>
            e.Source == loopNode.Id &&
            !string.Equals(e.Target, mergeNodeId, StringComparison.OrdinalIgnoreCase));

        if (string.IsNullOrWhiteSpace(edge?.Target))
        {
            throw new InvalidOperationException($"For loop node '{loopNode.Id}' does not have a loop body entry edge.");
        }

        return edge.Target;
    }

    /// <summary>
    /// Resolves a ForEach list reference. The value may be a literal list object, a template
    /// expression like <tt>{{RandomNumbers}}</tt>, or a variable name. Returns true when an
    /// enumerable collection (other than a string) is found.
    /// </summary>
    private static bool TryResolveForEachList(
        FlowExecutionContext flowExecutionContext,
        string listVarName,
        out System.Collections.IEnumerable enumerable)
    {
        enumerable = Array.Empty<object?>();

        if (string.IsNullOrWhiteSpace(listVarName))
        {
            return false;
        }

        var resolved = flowExecutionContext.ResolveTemplateObject(listVarName);
        var listObj = resolved;

        if (resolved is string key && !string.IsNullOrWhiteSpace(key))
        {
            if (!flowExecutionContext.TryGet(key, out listObj) || listObj is null)
            {
                return false;
            }
        }

        if (listObj is null)
        {
            return false;
        }

        if (listObj is System.Data.DataTable dt)
        {
            enumerable = dt.Rows;
            return true;
        }

        if (listObj is System.Data.DataRowCollection rowCollection)
        {
            enumerable = rowCollection;
            return true;
        }

        // Handle JsonElement arrays by converting them to a list of objects
        if (listObj is JsonElement jsonElement && jsonElement.ValueKind == JsonValueKind.Array)
        {
            var convertedList = new List<object?>();
            foreach (var item in jsonElement.EnumerateArray())
            {
                convertedList.Add(ConvertJsonElement(item));
            }
            enumerable = convertedList;
            return true;
        }

        // A JSON object (DynamicJson) is a single item, not a collection of key-value pairs.
        // DynamicJson implements IDictionary<string, object?> (and therefore IEnumerable), so
        // without this guard the loop would iterate over the object's KeyValuePair entries and
        // break downstream expressions like CurrentItem["Client Name"] (KeyValuePair has no indexer).
        if (listObj is DynamicJson)
        {
            enumerable = new List<object?> { listObj };
            return true;
        }

        if (listObj is System.Collections.IEnumerable en && listObj is not string)
        {
            enumerable = en;
            return true;
        }

        return false;
    }

    private static bool IsStartNodeType(string? nodeType)
    {
        return string.Equals(nodeType, "startNode", StringComparison.OrdinalIgnoreCase)
            || string.Equals(nodeType, "triggerNode", StringComparison.OrdinalIgnoreCase);
    }

    private static readonly HashSet<string> ExcludedOutputVariables = new(StringComparer.OrdinalIgnoreCase)
    {
        "_agent", "_caller", "_job",
    };

    private static FlowExecutionResult CreateCompletedResult(DateTimeOffset startTime, IReadOnlyList<NodeExecutionLog> logs, FlowExecutionContext? context = null)
    {
        return new FlowExecutionResult
        {
            IsSuccess = true,
            Status = FlowExecutionStatus.Completed,
            StartTime = startTime,
            EndTime = DateTimeOffset.UtcNow,
            NodeLogs = logs,
            OutputVariables = SnapshotOutputVariables(context),
        };
    }

    private static FlowExecutionResult CreateAbortedResult(DateTimeOffset startTime, IReadOnlyList<NodeExecutionLog> logs)
    {
        return new FlowExecutionResult
        {
            IsSuccess = false,
            Status = FlowExecutionStatus.Aborted,
            StartTime = startTime,
            EndTime = DateTimeOffset.UtcNow,
            NodeLogs = logs,
        };
    }

    private static FlowExecutionResult CreateFailedResult(DateTimeOffset startTime, IReadOnlyList<NodeExecutionLog> logs, string errorMessage)
    {
        return new FlowExecutionResult
        {
            IsSuccess = false,
            Status = FlowExecutionStatus.Failed,
            StartTime = startTime,
            EndTime = DateTimeOffset.UtcNow,
            NodeLogs = logs,
            ErrorMessage = errorMessage,
        };
    }

    /// <summary>
    /// Recursively converts a JsonElement into a form suitable for DynamicExpresso evaluation.
    /// Objects become DynamicJson (supports both dot-notation and string indexing), arrays
    /// become lists, and primitives are unwrapped. This delegates to
    /// <see cref="JsonToDynamicConverter.ConvertJsonElement"/> so all conversion paths
    /// produce consistent types.
    /// </summary>
    private static object? ConvertJsonElement(JsonElement element)
        => JsonToDynamicConverter.ConvertJsonElement(element);

    private static Dictionary<string, object?>? SnapshotOutputVariables(FlowExecutionContext? context)
    {
        if (context is null)
            return null;

        var snapshot = new Dictionary<string, object?>(StringComparer.OrdinalIgnoreCase);
        foreach (var kvp in context.Variables)
        {
            if (ExcludedOutputVariables.Contains(kvp.Key))
                continue;

            snapshot[kvp.Key] = kvp.Value;
        }

        return snapshot.Count > 0 ? snapshot : null;
    }

    /// <summary>
    /// Infers the strongest primitive type from a string value.
    /// Mirrors the legacy ActivityExecutorService.InferType behavior so that
    /// condition literals like "5", "true", or "2024-01-01" compare as numbers,
    /// booleans, or dates rather than as plain strings.
    /// </summary>
    private static object InferType(string value)
    {
        if (string.IsNullOrWhiteSpace(value))
            return value;

        if (bool.TryParse(value, out var boolResult))
            return boolResult;

        if (int.TryParse(value, out var intResult))
            return intResult;

        if (long.TryParse(value, out var longResult))
            return longResult;

        if (decimal.TryParse(value, out var decResult))
            return decResult;

        if (double.TryParse(value, out var dblResult))
            return dblResult;

        if (DateTime.TryParse(value, out var dtResult))
            return dtResult;

        return value;
    }

    private static List<TriggerInputSchema> ParseTriggerInputs(string? inputOutputObjectJson)
    {
        if (string.IsNullOrWhiteSpace(inputOutputObjectJson))
        {
            return [];
        }

        try
        {
            var entries = JsonSerializer.Deserialize<List<InputOutputSchemaEntry>>(inputOutputObjectJson, new JsonSerializerOptions
            {
                PropertyNameCaseInsensitive = true,
            });

            if (entries is null)
            {
                return [];
            }

            return entries
                .Where(e => string.Equals(e.Direction, "Input", StringComparison.OrdinalIgnoreCase))
                .Select(e => new TriggerInputSchema(e.Name, e.DefaultValue, e.Required))
                .ToList();
        }
        catch (JsonException)
        {
            return [];
        }
    }

    private sealed record InputOutputSchemaEntry(
        [property: JsonPropertyName("name")] string Name,
        [property: JsonPropertyName("direction")] string Direction,
        [property: JsonPropertyName("defaultValue")] object? DefaultValue = null,
        [property: JsonPropertyName("required")] bool Required = false);

    private sealed record TriggerInputSchema(string Name, object? DefaultValue, bool Required);
}
