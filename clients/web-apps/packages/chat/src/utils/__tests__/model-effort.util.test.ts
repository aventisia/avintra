import { describe, expect, it } from "vitest";

import { modelSupportsEffort } from "../model-effort.util";

describe("modelSupportsEffort", () => {
  it.each([
    "claude-opus-4-6",
    "claude-sonnet-4-6",
    "claude-opus-4-8",
    "claude-sonnet-5",
    "claude-fable-5",
    "claude-mythos-5",
    "claude-haiku-5-5",
    "claude-4.6-sonnet",
    "anthropic/claude-opus-4-7",
    "claude-opus-4-10",
    "Claude-Sonnet-4-6-20260101",
  ])("offers effort for the Claude model %s", (modelId) => {
    expect(modelSupportsEffort("anthropic", modelId)).toBe(true);
  });

  it.each([
    "claude-haiku-4-5",
    "claude-haiku-4-5-20251001",
    "claude-opus-4-5",
    "claude-3-7-sonnet",
    "gpt-5",
  ])("offers no effort for the anthropic model %s", (modelId) => {
    expect(modelSupportsEffort("anthropic", modelId)).toBe(false);
  });

  it("keeps the OpenAI reasoning rule", () => {
    expect(modelSupportsEffort("openai", "gpt-5")).toBe(true);
    expect(modelSupportsEffort("openai", "o3")).toBe(true);
    expect(modelSupportsEffort("openai", "gpt-4o-mini")).toBe(false);
    expect(modelSupportsEffort("openai", "gpt-5-chat")).toBe(false);
  });

  it.each([
    "gemini-2.5-pro",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3-pro-preview",
    "gemini-3.8-flash",
    "models/Gemini-4-pro",
  ])("offers effort for the Gemini thinking model %s", (modelId) => {
    expect(modelSupportsEffort("googlegemini", modelId)).toBe(true);
  });

  it.each(["gemini-2.0-flash", "gemini-1.5-pro", "gemini-pro"])(
    "offers no effort for the non-thinking Gemini model %s",
    (modelId) => {
      expect(modelSupportsEffort("googlegemini", modelId)).toBe(false);
    },
  );

  it.each(["grok-4.3", "grok-4.5", "grok-4.6", "grok-4.7", "grok-4.7-latest"])(
    "offers effort for the direct Grok reasoning model %s",
    (modelId) => {
      expect(modelSupportsEffort("xai", modelId)).toBe(true);
    },
  );

  it.each(["grok-4", "grok-4.20-reasoning", "grok-4.20-non-reasoning", "grok-3"])(
    "offers no effort for the direct Grok model %s",
    (modelId) => {
      expect(modelSupportsEffort("xai", modelId)).toBe(false);
    },
  );

  it.each([
    "deepseek/deepseek-r1",
    "deepseek/deepseek-r1-distill-qwen-32b",
    "qwen/qwq-32b",
    "qwen/qwen3-235b-a22b-thinking-2507",
    "x-ai/grok-4",
    "x-ai/grok-code-fast-1",
    "openai/gpt-5",
    "openai/o3-mini",
    "google/gemini-2.5-pro",
    "google/gemini-3-pro-preview",
    "anthropic/claude-opus-4-8",
    "anthropic/claude-3-5-sonnet",
  ])("offers effort for the OpenRouter reasoning model %s", (modelId) => {
    expect(modelSupportsEffort("openrouter", modelId)).toBe(true);
  });

  it.each([
    "deepseek/deepseek-chat",
    "qwen/qwen3-235b-a22b",
    "qwen/qwen3-coder",
    "openai/gpt-4o",
    "openai/gpt-5-chat",
    "google/gemini-2.0-flash",
    "meta-llama/llama-3.3-70b-instruct",
  ])("offers no effort for the OpenRouter model %s", (modelId) => {
    expect(modelSupportsEffort("openrouter", modelId)).toBe(false);
  });
});
