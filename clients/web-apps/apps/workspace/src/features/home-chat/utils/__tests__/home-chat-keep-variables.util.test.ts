import { beforeEach, describe, expect, it, vi } from "vitest";

import { isKeepingVariables, saveKeepingVariables } from "../home-chat-keep-variables.util";

describe("Keep my variables, remembered per chat", () => {
  beforeEach(() => {
    const items = new Map<string, string>();
    vi.stubGlobal("window", {
      localStorage: {
        getItem: (key: string) => items.get(key) ?? null,
        setItem: (key: string, value: string) => items.set(key, value),
      },
    });
  });

  it("is off until switched on, and only for that chat and person", () => {
    saveKeepingVariables("t1", "a@x", "chat-1", true);

    expect(isKeepingVariables("t1", "a@x", "chat-1")).toBe(true);
    expect(isKeepingVariables("t1", "a@x", "chat-2")).toBe(false);
    expect(isKeepingVariables("t1", "b@x", "chat-1")).toBe(false);
    expect(isKeepingVariables("t1", "a@x", undefined)).toBe(false);

    saveKeepingVariables("t1", "a@x", "chat-1", false);
    expect(isKeepingVariables("t1", "a@x", "chat-1")).toBe(false);
  });
});
