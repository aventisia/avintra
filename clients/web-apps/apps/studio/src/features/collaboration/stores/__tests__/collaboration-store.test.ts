import { describe, expect, it } from "vitest";

import type { LockDto } from "../../dtos/collaboration-dtos";
import { LockTargetType } from "../../dtos/collaboration-dtos";
import { useCollaborationStore } from "../collaboration-store";

const lock = (flowVersionId: string, targetId: string): LockDto => ({
  lockKey: `${flowVersionId}:FlowAction:${targetId}`,
  flowVersionId,
  targetType: LockTargetType.FlowAction,
  targetId,
  holderUserId: "editor@example.com",
  acquiredAt: "2026-11-19T10:00:00.000Z",
  expiresAt: "2026-11-19T10:01:00.000Z",
});

describe("collaboration store lock reconciliation", () => {
  it("replaces one flow version's locks from a snapshot without touching other versions", () => {
    const stale = lock("version-1", "Edit");
    const snapshot = lock("version-1", "Publish");
    const otherFlow = lock("version-2", "Edit");
    useCollaborationStore.setState({
      locks: { [stale.lockKey]: stale, [otherFlow.lockKey]: otherFlow },
    });

    useCollaborationStore.getState().syncFlowLocks("version-1", [snapshot]);

    expect(useCollaborationStore.getState().locks).toEqual({
      [snapshot.lockKey]: snapshot,
      [otherFlow.lockKey]: otherFlow,
    });
  });

  it("clears a flow version's locks when the snapshot is empty", () => {
    const stale = lock("version-1", "Edit");
    useCollaborationStore.setState({ locks: { [stale.lockKey]: stale } });

    useCollaborationStore.getState().syncFlowLocks("version-1", []);

    expect(useCollaborationStore.getState().locks).toEqual({});
  });
});
