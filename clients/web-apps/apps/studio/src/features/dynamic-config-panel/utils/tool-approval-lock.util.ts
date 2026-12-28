import { VOICE_AGENT_NODE_NAME } from "@/features/react-flow/utils/voice-agent-graph.util";

import { TEXT_AI_NODE_NAME } from "../constants/ai-node-names.constant";

const AUTO_APPROVAL_NODE_NAMES = new Set([VOICE_AGENT_NODE_NAME, TEXT_AI_NODE_NAME]);

export const shouldLockToolApprovalToAuto = (nodeName?: string) =>
  Boolean(nodeName && AUTO_APPROVAL_NODE_NAMES.has(nodeName));
