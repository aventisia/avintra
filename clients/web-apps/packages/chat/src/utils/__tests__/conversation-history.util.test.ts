import { buildContentPartsFromFrames } from "@avplatform/assistant-chat/content-parts";
import { groupConversationMessages } from "@avplatform/assistant-chat/conversation-messages";
import { describe, expect, it } from "vitest";

import { toChatMarkdown } from "../conversation-history.util";

const PRIMARY_AGENT = {
  id: "flow-primary",
  name: "Support Agent",
  versionId: "version-primary",
  role: "primary",
  depth: 0,
};

const MANAGER_AGENT = {
  id: "flow-manager",
  name: "Billing Manager",
  versionId: "version-manager",
  role: "manager",
  depth: 1,
};

describe("toChatMarkdown", () => {
  it("writes the title, each message under its speaker and text attachments by name", () => {
    const markdown = toChatMarkdown("Q3 plan", [
      {
        id: "u1",
        role: "User",
        content: 'Summarize this\n\n<attachment name="notes.md">\nline\n</attachment>',
      },
      { id: "a1", role: "Assistant", content: "Here is the **summary**." },
      { id: "s1", role: "System", content: "hidden" },
    ]);

    expect(markdown).toBe(
      "# Q3 plan\n\n## You\n\nSummarize this\n\n_Attached: notes.md_\n\n## Assistant\n\nHere is the **summary**.\n",
    );
  });
});

describe("groupConversationMessages", () => {
  it("restores a stored rating on the reply", () => {
    const [, reply] = groupConversationMessages([
      { id: "u1", role: "User", content: "Hi" },
      { id: "a1", role: "Assistant", content: "Hello", metadata: { feedback: "negative" } },
    ]);

    expect(reply?.metadata).toEqual({ submittedFeedback: { type: "negative" } });
  });

  it("keeps the last stored agent available to the fallback label", () => {
    const [, reply] = groupConversationMessages([
      { id: "u1", role: "User", content: "Hi" },
      {
        id: "a1",
        role: "Assistant",
        content: "Hello",
        metadata: { agent: PRIMARY_AGENT },
      },
      {
        id: "a2",
        role: "Assistant",
        content: "I can refund that.",
        metadata: { agent: MANAGER_AGENT },
      },
    ]);

    expect((reply?.metadata as { custom?: { agent?: unknown } }).custom?.agent).toEqual(
      MANAGER_AGENT,
    );
  });
});

describe("voice agent content parts", () => {
  it("renders the identity label and the handover divider in frame order", () => {
    const parts = buildContentPartsFromFrames([
      { type: "agent", output: PRIMARY_AGENT },
      {
        type: "handover",
        output: {
          requestId: "request-1",
          from: PRIMARY_AGENT,
          to: MANAGER_AGENT,
          reason: "billing dispute",
        },
      },
      { type: "agent", output: MANAGER_AGENT },
      { type: "delta", output: "I can refund that." },
    ]);

    expect(parts.map((part) => (part.type === "data" ? part.name : part.type))).toEqual([
      "agent",
      "handover",
      "agent",
      "text",
    ]);
    expect(parts[1]?.data).toMatchObject({
      requestId: "request-1",
      phase: "completed",
      to: MANAGER_AGENT,
    });
  });

  it("marks a failed handover part", () => {
    const parts = buildContentPartsFromFrames([
      {
        type: "handover.failed",
        output: {
          requestId: "request-1",
          from: PRIMARY_AGENT,
          to: MANAGER_AGENT,
          code: "manager_unavailable",
          message: "The manager agent could not be reached.",
        },
      },
    ]);

    expect(parts[0]?.data?.phase).toBe("failed");
  });
});
