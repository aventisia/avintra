import { describe, expect, it } from "vitest";

import type { LockDto } from "../../dtos/collaboration-dtos";
import { LockTargetType } from "../../dtos/collaboration-dtos";
import {
  AGENT_EDIT_LOCK_TARGET_ID,
  agentEditLockKey,
  findAgentEditLock,
  isLockActive,
} from "../agent-edit-lock.util";

const now = new Date("2026-11-19T10:00:30.000Z").getTime();

const lock = (overrides: Partial<LockDto> = {}): LockDto => ({
  lockKey: agentEditLockKey("version-1"),
  flowVersionId: "version-1",
  targetType: LockTargetType.FlowAction,
  targetId: AGENT_EDIT_LOCK_TARGET_ID,
  holderUserId: "editor@example.com",
  holderDisplayName: "Editor",
  acquiredAt: "2026-11-19T10:00:00.000Z",
  expiresAt: "2026-11-19T10:01:00.000Z",
  ...overrides,
});

describe("agent edit lock helpers", () => {
  it("builds the persisted whole-agent FlowAction lock key", () => {
    expect(agentEditLockKey("version-1")).toBe("version-1:FlowAction:Edit");
  });

  it("finds the active whole-agent edit lock for a version", () => {
    const editLock = lock();
    const locks = {
      [agentEditLockKey("version-1")]: editLock,
      [agentEditLockKey("version-2")]: lock({ flowVersionId: "version-2" }),
    };

    expect(findAgentEditLock(locks, "version-1", now)).toBe(editLock);
    expect(findAgentEditLock(locks, "version-3", now)).toBeUndefined();
  });

  it("ignores expired locks so stale notices and acquisitions do not stick", () => {
    const expired = lock({ expiresAt: "2026-11-19T10:00:00.000Z" });
    const locks = { [expired.lockKey]: expired };

    expect(isLockActive(expired, now)).toBe(false);
    expect(isLockActive(lock(), now)).toBe(true);
    expect(isLockActive(undefined, now)).toBe(false);
    expect(findAgentEditLock(locks, "version-1", now)).toBeUndefined();
  });
});
