import { useUserSessionStore } from "@avplatform/ui/stores";
import { LockIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { useShallow } from "zustand/react/shallow";

import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { useCollaborationStore } from "../stores/collaboration-store";
import { agentEditLockKey, findAgentEditLock } from "../utils/agent-edit-lock.util";

/**
 * Banner shown when a flow-level action is locked by another user, or when a
 * whole-agent edit lock for a Chat or Voice agent is held by another user.
 */
export const FlowActionLockBanner = () => {
  const flowVersionId = useCurrentFlowStore((state) => state.currentFlow.versionId);
  const userEmail = useUserSessionStore((state) => state.userSession?.email);
  const { locks, flowActionLocks } = useCollaborationStore(
    useShallow((state) => ({
      locks: state.locks,
      flowActionLocks: state.flowActionLocks,
    })),
  );

  const rawEditLock = flowVersionId ? locks[agentEditLockKey(flowVersionId)] : undefined;
  const [, setExpiryTick] = useState(0);
  useEffect(() => {
    if (!rawEditLock) return;
    const remaining = new Date(rawEditLock.expiresAt).getTime() - Date.now();
    if (remaining <= 0) return;
    const timeout = setTimeout(() => setExpiryTick((tick) => tick + 1), remaining + 1000);
    return () => clearTimeout(timeout);
  }, [rawEditLock]);

  const editLock = flowVersionId ? findAgentEditLock(locks, flowVersionId) : undefined;
  if (editLock && editLock.holderUserId !== userEmail) {
    return (
      <div className="pointer-events-none flex items-center gap-2 rounded-md border border-warn/40 bg-surface px-3 py-1.5 text-xs font-medium text-ink shadow-pop">
        <LockIcon className="h-3.5 w-3.5 text-warn" />
        <span>{editLock.holderDisplayName ?? "Another user"} is editing this agent.</span>
      </div>
    );
  }

  const publishLock = flowVersionId ? flowActionLocks[`${flowVersionId}:Publish`] : undefined;
  if (!publishLock) return null;

  return (
    <div className="pointer-events-none flex items-center gap-2 rounded-md border border-warn/40 bg-surface px-3 py-1.5 text-xs font-medium text-ink shadow-pop">
      <LockIcon className="h-3.5 w-3.5 text-warn" />
      <span>
        {publishLock.holderDisplayName ?? "Another user"} is publishing this agent. Publishing is
        temporarily blocked.
      </span>
    </div>
  );
};
