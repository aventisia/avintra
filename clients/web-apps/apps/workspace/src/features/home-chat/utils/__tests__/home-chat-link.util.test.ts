import { describe, expect, it } from "vitest";

import { homeChatConversationHref } from "../home-chat-link.util";

describe("home chat link", () => {
  it("carries the agent so the locked composer can be restored", () => {
    expect(homeChatConversationHref("conversation-1", "version-1")).toBe(
      "/c/conversation-1?agent=version-1",
    );
  });

  it("leaves an agent-less chat on the plain conversation route", () => {
    expect(homeChatConversationHref("conversation-1")).toBe("/c/conversation-1");
    expect(homeChatConversationHref("conversation-1", null)).toBe("/c/conversation-1");
  });
});
