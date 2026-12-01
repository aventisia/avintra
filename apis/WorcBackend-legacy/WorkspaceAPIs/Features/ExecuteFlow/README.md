### User flow

1. User create a flow in reactflow canvas by adding node after node.
2. User adds few conditional node which will have 2 or more branches.
3. User adds loop node which will have a branch that will loop back to the same node here and there in the flow.
4. User saves the flow and clicks on execute button.
5. If user does not save the flow and clicks on execute button, then we will show a confirmation dialog to user that there are unsaved changes in the flow, do you want to save the flow before executing? If user clicks on yes, then we will save the flow and execute it, if user clicks on no, then we will execute the flow without saving it or if he cancels the dialog, then we will not execute the flow.
6. If the flow has only the start node and placeholder nodes, then the give message to user that the flow is empty and cannot be executed.
7. User will be able to see the execution status of each node in the flow in real time.
8. While execution is happening, user can hover over the executed node to see the logged input and output data of that node.
9. If any node fails during execution, user will be able to see the error message and the flow will stop executing further nodes.
10. If the flow executes successfully, user will see a success message at the end of the flow execution.

### Technical flow

1. When user clicks on execute button, `POST /execute-flow/execute` is called.
2. Validate flow version id and check if the flow is in executable state. If not, return an error message to the user.
3. Check if user or the api key (if the flow is triggered via external API) has the necessary permissions to execute the flow. If not, return an error message to the user.
4. The backend will fetch the flow metadata and nodes and edges array from the database using the flowVersionId.
5. Parse the reactflowObject to create a structured representation of the flow that can be easily processed by the ExecutorLibrary.
6. Create a Job in the database to track the execution of the flow. This job will have a unique jobId that will be used to log the execution status and input/output data of each node in the flow.
7. Sends a notification to frontend that the flow execution has started and provide the jobId for real-time updates.
8. Parsed flow data will be passed to the ExecutorLibrary's FlowProcessor for execution.
9. FlowProcessor will pick the first "startNode" node from nodes list in the flow and starts a while loop which will continue until there are no more nodes to execute.
10. Inside the while loop, FlowProcessor will execute the current node and update the execution status of the node in the database.
11. If the node execution is successful, FlowProcessor will check for the next nodes to execute based on the edges array and the output of the current node.
12. If there are conditional nodes, FlowProcessor will evaluate the conditions and determine which branch to execute next.
13. If conditional node has multiple branches, FlowProcessor will execute the branch whose condition is satisfied and skip the other branches.
14. If there is a loop node, FlowProcessor will execute the loop body and then check the loop condition to determine whether to execute the loop body again or move to the next node.
15. If any node execution fails, FlowProcessor will update the execution status of the node as "failed" in the database and stop the execution of further nodes.
16. If the flow executes successfully, FlowProcessor will update the execution status of all nodes as "success" in the database and return a success message to the user.
17. The frontend will listen for real-time updates on the execution status of each node and display it to the user.
18. The frontend will also listen for real-time updates on the logged input and output data of each node and display it to the user when they hover over the executed node.

### Node execution flow

1. `shared/ExecutorLibrary/FlowProcessor/NodeProcessor.cs` executes one node per call through a single `ExecuteAsync` method.
2. `PreprocessNode` first remaps special node types (Corsair, cloud connector, custom tool, AI nodes) to their class name and inputs; a trailing `Activity` suffix is rewritten to `Node` for older flows.
3. The class name is resolved through `NodeTypeCache`, built once by `BuildNodeTypeCache` from every `BaseNode` subclass in the loaded `NodeLibrary.*` assemblies. An unknown class name returns a failed result.
4. The node is instantiated, its inputs are mapped to `InArgument` properties, and `InternalExecuteAsync` runs it; outputs and `IsSuccess` are collected into a `NodeExecutionResult` with an input/output log.
5. New node types need no NodeProcessor change: adding a `BaseNode` subclass to a `NodeLibrary.*` assembly makes it resolvable.

### Endpoints

- `POST /execute-flow/execute`: executes a flow version for the signed-in user.
- `POST /execute-flow/webhook`: executes a published flow from an external caller.

> API key authentication for `POST /execute-flow/webhook` is now handled by the centralized tenant-scoped `ApiKey` entity via the `[ApiKeyAuthorize("webhookTrigger")]` attribute. The caller must provide `X-API-KEY` and `X-TENANT-ID` headers. The key must have the `webhookTrigger` permission. Only published flows can be executed via this endpoint.
