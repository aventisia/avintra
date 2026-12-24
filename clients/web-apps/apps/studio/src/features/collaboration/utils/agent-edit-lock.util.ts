import type { LockDto } from "../dtos/collaboration-dtos";
import { LockTargetType } from "../dtos/collaboration-dtos";

export const AGENT_EDIT_LOCK_TARGET_ID = "Edit";

/** Lock key for the whole-agent edit lock of one flow version. */
export const agentEditLockKey = (flowVersionId: string) =>
  `${flowVersionId}:${LockTargetType.FlowAction}:${AGENT_EDIT_LOCK_TARGET_ID}`;

/** Returns the persisted whole-agent edit lock for the version, if any. */
export const findAgentEditLock = (locks: Record<string, LockDto>, flowVersionId: string) =>
  locks[agentEditLockKey(flowVersionId)];
