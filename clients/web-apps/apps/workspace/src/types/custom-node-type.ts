// IMPORTANT NOTE: Add same node type in src/constants/custom-node-type-obj.ts
export type CustomNodeType =
  | "triggerNode"
  | "plusNode"
  | "plusFirstNode"
  | "mergeBranchesNode"
  | "branchStartNode"
  | "branchNode1"
  | "branchEndNode"
  | "activityNode"
  | "cloudConnectorNode"
  | "ifElseNode"
  | "conditionalNode"
  | "whileLoopNode"
  | "forLoopNode"
  | "forEachLoopNode"
  | "flowEndNode"
  | "aiNode"
  | "callAgentNode";
