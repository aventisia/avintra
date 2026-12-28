import { ModelProviderEnum } from "@avplatform/ui/enums";
import { describe, expect, it, vi } from "vitest";

import { getProviderIconByType } from "@/features/05-tenant-admin/model-providers/constants/model-provider-definitions";

import { type HomeChatModelDto } from "../../dtos/home-chat-model.dto";

// IMPORTANT NOTE: the chat barrel pulls browser-only UI modules; this test only needs its pure model helpers.
vi.stubGlobal("window", { crypto: globalThis.crypto });
const { buildHomeChatModels, groupHomeChatModels } = await import("../home-chat-models.util");

const row = (
  providerType: ModelProviderEnum,
  modelId: string,
  usesPlatformCredits = false,
): HomeChatModelDto => ({ providerType, modelId, usesPlatformCredits });

describe("building Home chat models", () => {
  it("maps a workspace model to a picker option with effort and web search", () => {
    const [model] = buildHomeChatModels(
      [row(ModelProviderEnum.OpenAI, "gpt-5")],
      () => "openai.svg",
    );

    expect(model).toMatchObject({
      key: "openai::gpt-5",
      provider: "openai",
      providerLabel: "OpenAI",
      label: "GPT-5",
      supportsEffort: true,
      supportsWebSearch: true,
      providerIcon: "openai.svg",
      usesPlatformCredits: false,
    });
  });

  it("maps Gemini, Anthropic and Ollama provider names to the pipeline names", () => {
    const models = buildHomeChatModels([
      row(ModelProviderEnum.Google, "gemini-2.5-flash-lite"),
      row(ModelProviderEnum.Anthropic, "claude-opus-4-6"),
      row(ModelProviderEnum.Ollama, "llama3.1"),
    ]);

    expect(models.map((model) => model.provider)).toEqual(["googlegemini", "anthropic", "ollama"]);
    expect(models[1]?.supportsEffort).toBe(true);
  });

  it("offers effort and web search for a Grok model on the workspace's xAI credential", () => {
    const [model] = buildHomeChatModels([row(ModelProviderEnum.Xai, "grok-4.7")], () => "xai.svg");

    expect(model).toMatchObject({
      key: "xai::grok-4.7",
      provider: "xai",
      providerLabel: "xAI",
      providerIcon: "xai.svg",
      supportsEffort: true,
      supportsWebSearch: true,
    });
  });

  it("shows the xAI icon for the backend's serialized provider type", () => {
    const [model] = buildHomeChatModels(
      [row("Xai" as ModelProviderEnum, "grok-4.7")],
      getProviderIconByType,
    );

    expect(model).toMatchObject({
      provider: "xai",
      providerIcon: "/brand-img/xai.svg",
    });
  });

  it("hides effort where a Grok model does not accept it but keeps search", () => {
    const [model] = buildHomeChatModels([row(ModelProviderEnum.Xai, "grok-4")]);

    expect(model).toMatchObject({
      supportsEffort: false,
      supportsWebSearch: true,
    });
  });

  it("hides platform-credit web search for a Gemini thinking model", () => {
    const [model] = buildHomeChatModels([row(ModelProviderEnum.Google, "gemini-3.8-flash", true)]);

    expect(model).toMatchObject({
      supportsEffort: true,
      supportsWebSearch: false,
      usesPlatformCredits: true,
    });
  });

  it("marks the platform model as platform-paid and hides web search on it", () => {
    const [model] = buildHomeChatModels(
      [row(ModelProviderEnum.OpenAI, "gpt-4o-mini", true)],
      () => "openai.svg",
    );

    expect(model).toMatchObject({
      label: "GPT-4o mini",
      usesPlatformCredits: true,
      supportsWebSearch: false,
    });
    expect(model?.providerIcon).toBeUndefined();
  });

  it("drops a legacy token-limit suffix", () => {
    const [model] = buildHomeChatModels([row(ModelProviderEnum.OpenAI, "gpt-4o/4096")]);

    expect(model?.modelId).toBe("gpt-4o");
  });

  it("keeps workspace billing for a gemini-prefixed copy of the platform model", () => {
    const models = buildHomeChatModels([
      row(ModelProviderEnum.Google, "gemini/gemini-2.5-flash-lite"),
      row(ModelProviderEnum.Google, "gemini-2.5-flash-lite", true),
    ]);

    expect(models).toHaveLength(1);
    expect(models[0]).toMatchObject({
      modelId: "gemini-2.5-flash-lite",
      usesPlatformCredits: false,
    });
  });

  it("keeps one option for an alias and its prefixed copy", () => {
    const models = buildHomeChatModels([
      row(ModelProviderEnum.OpenAI, "openai/gpt-4o"),
      row(ModelProviderEnum.OpenAI, "gpt-4o"),
    ]);

    expect(models).toHaveLength(1);
    expect(models[0]?.modelId).toBe("gpt-4o");
  });
});

describe("grouping Home chat models", () => {
  it("puts the platform group last and labels its billing", () => {
    const groups = groupHomeChatModels(
      buildHomeChatModels([
        row(ModelProviderEnum.OpenAI, "gpt-5"),
        row(ModelProviderEnum.Google, "gemini-2.5-flash-lite", true),
      ]),
    );

    expect(groups.map((group) => group.label)).toEqual(["OpenAI", "Aventisia"]);
    expect(groups[1]?.models[0]).toMatchObject({
      label: "Gemini 2.5 Flash Lite",
      detail: "Runs on platform credits",
      usesPlatformCredits: true,
    });
  });

  it("returns only the platform group when the workspace offers no model", () => {
    const groups = groupHomeChatModels(
      buildHomeChatModels([row(ModelProviderEnum.OpenAI, "gpt-4o-mini", true)]),
    );

    expect(groups).toHaveLength(1);
    expect(groups[0]?.label).toBe("Aventisia");
  });
});
