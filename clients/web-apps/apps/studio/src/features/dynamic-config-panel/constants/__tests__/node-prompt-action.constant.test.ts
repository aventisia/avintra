import { describe, expect, it } from "vitest";

import { resolvePromptAction } from "../node-prompt-action.constant";

describe("resolvePromptAction", () => {
  it("gives Text AI its own target, also inside a Chat Agent flow", () => {
    expect(resolvePromptAction("CreateInferencingAIAgent", true).promptTarget).toBe(
      "TextAgentPrompt",
    );
    expect(resolvePromptAction("CreateInferencingAIAgent", false).promptTarget).toBe(
      "TextAgentPrompt",
    );
    expect(resolvePromptAction("CreateInferencingAIAgent", false).height).toBe("20rem");
  });

  it("gives Image AI its own target, also inside a Chat Agent flow", () => {
    expect(resolvePromptAction("CreateImageAIAgent", true).promptTarget).toBe("ImageAgentPrompt");
    expect(resolvePromptAction("CreateImageAIAgent", true).height).toBe("16rem");
  });

  it("keeps the Chat Agent system prompt target for other nodes in a Chat Agent flow", () => {
    expect(resolvePromptAction("CreateConversationAIAgent", true)).toEqual({
      promptTarget: "ChatAgentSystemPrompt",
    });
  });

  it("offers no action for other nodes outside a Chat Agent flow", () => {
    expect(resolvePromptAction("CreateVoiceAIAgent", false)).toEqual({});
    expect(resolvePromptAction(undefined, false)).toEqual({});
  });
});
