// The package entry pulls in the UI package, which needs a browser.
import { buildContentPartsFromFrames } from "@avplatform/assistant-chat/content-parts";
import { describe, expect, it } from "vitest";

import { NAVIGATE_TOOL_NAME } from "../chat-intent.util";

describe("stream frames → parts", () => {
  it("keeps reasoning, skill, navigate call and text in order", () => {
    const parts = buildContentPartsFromFrames([
      { type: "reasoning", output: "Looking " },
      { type: "reasoning", output: "for the page" },
      { type: "skill", output: { name: "navigation" } },
      {
        type: "tool_call",
        output: { tool_call_id: "nav-1", name: NAVIGATE_TOOL_NAME, args: { route: "/agents" } },
      },
      { type: "tool_call", output: { tool_call_id: "nav-1", content: "ok" } },
      { type: "delta", output: "Here " },
      { type: "delta", output: "it is." },
      { type: "done", output: "Here it is." },
    ]);

    expect(parts).toEqual([
      { type: "reasoning", text: "Looking for the page" },
      { type: "data", name: "skill", data: { name: "navigation" } },
      expect.objectContaining({
        type: "tool-call",
        toolCallId: "nav-1",
        toolName: NAVIGATE_TOOL_NAME,
        args: { route: "/agents" },
        result: "ok",
      }),
      { type: "text", text: "Here it is." },
    ]);
  });

  it("marks typed and automatic skills and drops unknown skill sources", () => {
    const parts = buildContentPartsFromFrames([
      { type: "skill", output: { name: "format-934", source: "typed" } },
      { type: "skill", output: { name: "research-934", source: "automatic" } },
      { type: "skill", output: { name: "legacy-skill", source: "other" } },
    ]);

    expect(parts).toEqual([
      { type: "data", name: "skill", data: { name: "format-934", source: "typed" } },
      {
        type: "data",
        name: "skill",
        data: { name: "research-934", source: "automatic" },
      },
      { type: "data", name: "skill", data: { name: "legacy-skill" } },
    ]);
  });

  it("expires an approval nobody decided and shows stream errors as text", () => {
    const parts = buildContentPartsFromFrames([
      { type: "approval_required", output: { tool_call_id: "a-1", name: "send_email", args: {} } },
      { type: "error", message: "Model unavailable" },
    ]);

    expect(parts[0]).toMatchObject({ approval: { id: "a-1", resolution: "expired" } });
    expect(parts[1]).toEqual({ type: "text", text: "Model unavailable" });
  });

  it("adds a sources part after the text and replays it from recorded frames", () => {
    const source = { title: "Docs", url: "https://docs.dev/a", domain: "docs.dev" };
    const parts = buildContentPartsFromFrames([
      { type: "delta", output: "Answer [1]." },
      { type: "sources", output: [source, { title: "bad" }, 7] },
      { type: "done", output: "Answer [1]." },
    ]);

    expect(parts).toEqual([
      { type: "text", text: "Answer [1]." },
      { type: "data", name: "sources", data: [source] },
    ]);
  });

  it("ignores a malformed sources frame", () => {
    const parts = buildContentPartsFromFrames([
      { type: "delta", output: "Hi" },
      { type: "sources", output: "nope" },
      { type: "sources", output: [{ title: "no url" }] },
    ]);

    expect(parts).toEqual([{ type: "text", text: "Hi" }]);
  });

  it("uses the done text when no deltas streamed", () => {
    expect(buildContentPartsFromFrames([{ type: "done", output: "Hi" }])).toEqual([
      { type: "text", text: "Hi" },
    ]);
  });
});
