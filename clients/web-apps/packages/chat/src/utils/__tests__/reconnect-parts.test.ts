import { createContentPartsBuilder } from "@avplatform/assistant-chat/content-parts";
import { describe, expect, it } from "vitest";

/**
 * A revoked connection is a tool-call part the UI can turn into a Reconnect
 * card; every other failure stays a plain error result.
 */
describe("content parts reconnect marker", () => {
  it("keeps the credential id on a reconnect_required result", () => {
    const builder = createContentPartsBuilder();

    builder.apply({
      type: "tool_call",
      output: { tool_call_id: "call-1", name: "gmail_api_messages_list" },
    });
    builder.apply({
      type: "tool_call",
      output: {
        tool_call_id: "call-1",
        name: "gmail_api_messages_list",
        content: "The connection expired.",
        status: "reconnect_required",
        credential_id: "credential-1",
        credential_scope: "User",
      },
    });

    expect(builder.parts).toHaveLength(1);
    expect(builder.parts[0].reconnectCredentialId).toBe("credential-1");
    expect(builder.parts[0].reconnectCredentialScope).toBe("User");
    expect(builder.parts[0].isPreliminary).toBeUndefined();
    expect(builder.parts[0].isError).toBeUndefined();
  });

  it("does not mark ordinary tool errors as reconnects", () => {
    const builder = createContentPartsBuilder();

    builder.apply({
      type: "tool_call",
      output: {
        tool_call_id: "call-2",
        name: "gmail_api_messages_list",
        content: "boom",
        status: "error",
      },
    });

    expect(builder.parts[0].reconnectCredentialId).toBeUndefined();
    expect(builder.parts[0].isError).toBe(true);
  });
});
