import { describe, expect, it } from "vitest";

import {
  homeChatConversationHref,
  parseHomeChatAgentParam,
  resolveHomeChatFlowVersionId,
} from "../home-chat-link.util";

describe("home chat link", () => {
  it("carries the agent so the locked composer can be restored", () => {
    expect(homeChatConversationHref("conversation-1", "version-1")).toBe(
      "/c/conversation-1?agent=version-1",
    );
  });

  it("leaves an agent-less chat on the plain conversation route", () => {
    expect(homeChatConversationHref("conversation-1")).toBe("/c/conversation-1");
    expect(homeChatConversationHref("conversation-1", null)).toBe("/c/conversation-1");
    expect(homeChatConversationHref("conversation-1", "")).toBe("/c/conversation-1");
  });

  it("encodes agent ids with URL-meaningful characters", () => {
    expect(homeChatConversationHref("conversation-1", "a/b+c%d e")).toBe(
      "/c/conversation-1?agent=a%2Fb%2Bc%25d%20e",
    );
  });
});

describe("parse home chat agent param", () => {
  const guid = "3f6b2c10-7a4e-4b1d-9f2a-5c8d3e6f7a01";

  it("accepts a flow-version GUID", () => {
    expect(parseHomeChatAgentParam(guid)).toBe(guid);
  });

  it("rejects missing, blank and non-GUID values", () => {
    expect(parseHomeChatAgentParam(null)).toBeUndefined();
    expect(parseHomeChatAgentParam(undefined)).toBeUndefined();
    expect(parseHomeChatAgentParam("")).toBeUndefined();
    expect(parseHomeChatAgentParam("   ")).toBeUndefined();
    expect(parseHomeChatAgentParam("version-1")).toBeUndefined();
    expect(parseHomeChatAgentParam("3f6b2c10-7a4e-4b1d")).toBeUndefined();
  });
});

describe("resolve home chat flow version", () => {
  it("prefers the stored conversation once it loads", () => {
    expect(resolveHomeChatFlowVersionId("stored-id", true, "url-id")).toBe("stored-id");
  });

  it("drops the URL agent when the stored chat is agent-less", () => {
    expect(resolveHomeChatFlowVersionId(null, true, "url-id")).toBeUndefined();
    expect(resolveHomeChatFlowVersionId(undefined, true, "url-id")).toBeUndefined();
  });

  it("uses the URL agent before the conversation loads", () => {
    expect(resolveHomeChatFlowVersionId(undefined, false, "url-id")).toBe("url-id");
    expect(resolveHomeChatFlowVersionId("stored-id", false, "url-id")).toBe("url-id");
  });

  it("stays agent-less without either", () => {
    expect(resolveHomeChatFlowVersionId(undefined, false, undefined)).toBeUndefined();
    expect(resolveHomeChatFlowVersionId(null, true, undefined)).toBeUndefined();
  });
});
