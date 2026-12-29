import type { LockDto } from "../dtos/collaboration-dtos";
import { LockTargetType } from "../dtos/collaboration-dtos";

export const AGENT_EDIT_LOCK_TARGET_ID = "Edit";

/** Lock key for the whole-agent edit lock of one flow version. */
export const agentEditLockKey = (flowVersionId: string) =>
  `${flowVersionId}:${LockTargetType.FlowAction}:${AGENT_EDIT_LOCK_TARGET_ID}`;

/** Whether a lock's server-side TTL has not elapsed yet. */
export const isLockActive = (lock: LockDto | undefined, now = Date.now()) =>
  !!lock && new Date(lock.expiresAt).getTime() > now;

/** Returns the active persisted whole-agent edit lock for the version, if any. */
export const findAgentEditLock = (
  locks: Record<string, LockDto>,
  flowVersionId: string,
  now = Date.now(),
) => {
  const lock = locks[agentEditLockKey(flowVersionId)];
  return isLockActive(lock, now) ? lock : undefined;
};
