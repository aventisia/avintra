import { useUserSessionStore } from "@avplatform/ui/stores";
import { useEffect } from "react";

import type { LockDto } from "@/features/collaboration/dtos/collaboration-dtos";

import { LockTargetType } from "../dtos/collaboration-dtos";
import { useCollaborationStore } from "../stores/collaboration-store";
import {
  AGENT_EDIT_LOCK_TARGET_ID,
  agentEditLockKey,
  isLockActive,
} from "../utils/agent-edit-lock.util";

const REFRESH_INTERVAL_MS = 20_000;

type UseAgentEditLockArgs = {
  enabled: boolean;
  canEdit: boolean;
  flowVersionId: string;
  acquireLock: (
    targetType: LockTargetType,
    targetId: string,
    options?: { force?: boolean },
  ) => Promise<LockDto | null>;
  refreshLock: (lockKey: string) => Promise<boolean>;
  releaseLock: (lockKey: string) => Promise<void>;
};

/** Takes and holds the whole-agent edit lock while a Chat or Voice agent editor is open. */
export const useAgentEditLock = ({
  enabled,
  canEdit,
  flowVersionId,
  acquireLock,
  refreshLock,
  releaseLock,
}: UseAgentEditLockArgs) => {
  const isConnected = useCollaborationStore((state) => state.isConnected);
  const userEmail = useUserSessionStore((state) => state.userSession?.email);

  useEffect(() => {
    if (!enabled || !canEdit || !flowVersionId || !isConnected || !userEmail) return;

    const lockKey = agentEditLockKey(flowVersionId);
    let cancelled = false;
    let heldByUs = false;

    const syncLock = async (force: boolean) => {
      let current: LockDto | undefined = useCollaborationStore.getState().locks[lockKey];
      if (current && current.holderUserId !== userEmail && !isLockActive(current)) {
        useCollaborationStore.getState().removeLock(lockKey);
        current = undefined;
      }
      if (current && current.holderUserId !== userEmail) return;

      let shouldForce = force;
      if (current?.holderUserId === userEmail) {
        const refreshed = await refreshLock(lockKey);
        if (cancelled) return;
        if (refreshed) {
          heldByUs = true;
          return;
        }
        // IMPORTANT NOTE: a failed refresh means our cached lock may already be gone or
        // expired; re-acquire with force so a stale store entry cannot short-circuit the hub call.
        shouldForce = true;
      }

      const result = await acquireLock(LockTargetType.FlowAction, AGENT_EDIT_LOCK_TARGET_ID, {
        force: shouldForce,
      });
      if (cancelled) {
        if (result?.holderUserId === userEmail) void releaseLock(lockKey);
        return;
      }
      heldByUs = result?.holderUserId === userEmail;
    };

    void syncLock(true);
    const interval = window.setInterval(() => {
      void syncLock(heldByUs);
    }, REFRESH_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(interval);
      const current = useCollaborationStore.getState().locks[lockKey];
      if (heldByUs || current?.holderUserId === userEmail) {
        void releaseLock(lockKey);
      }
    };
  }, [
    enabled,
    canEdit,
    flowVersionId,
    isConnected,
    userEmail,
    acquireLock,
    refreshLock,
    releaseLock,
  ]);
};
