import { afterEach, describe, expect, it, vi } from "vitest";

import {
  getHomeChatComposerPreferences,
  getHomeChatRememberedSettings,
  resolveHomeChatModel,
  saveHomeChatComposerPreferences,
} from "../home-chat-model-preference.util";

const createStorage = () => {
  const values = new Map<string, string>();
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => {
      values.set(key, value);
    },
  } as unknown as Storage;
};

const useStorage = (storage: Storage) => vi.stubGlobal("window", { localStorage: storage });

afterEach(() => vi.unstubAllGlobals());

describe("home chat composer preferences", () => {
  it("starts from the legacy model key and no effort or web search", () => {
    const storage = createStorage();
    storage.setItem("home-chat-model:tenant:user@aventisia.com", "openai::gpt-5");
    useStorage(storage);

    expect(getHomeChatComposerPreferences("tenant", "user@aventisia.com")).toEqual({
      modelKey: "openai::gpt-5",
      effort: null,
      webSearch: false,
    });
  });

  it("round-trips the model, effort and web search", () => {
    useStorage(createStorage());
    const preferences = {
      modelKey: "anthropic::claude-opus-4-6",
      effort: "high",
      webSearch: true,
    } as const;

    saveHomeChatComposerPreferences("tenant", "user@aventisia.com", preferences);

    expect(getHomeChatComposerPreferences("tenant", "user@aventisia.com")).toEqual(preferences);
  });

  it("drops a stored effort the picker cannot show", () => {
    const storage = createStorage();
    useStorage(storage);
    storage.setItem(
      "home-chat-composer:tenant:user@aventisia.com",
      JSON.stringify({ modelKey: null, effort: "extreme", webSearch: false }),
    );

    expect(getHomeChatComposerPreferences("tenant", "user@aventisia.com")).toEqual({
      modelKey: null,
      effort: null,
      webSearch: false,
    });
  });

  it("falls back to empty preferences when storage holds invalid JSON", () => {
    const storage = createStorage();
    useStorage(storage);
    storage.setItem("home-chat-composer:tenant:user@aventisia.com", "{");

    expect(getHomeChatComposerPreferences("tenant", "user@aventisia.com")).toEqual({
      modelKey: null,
      effort: null,
      webSearch: false,
    });
  });
});

describe("home chat remembered conversation settings", () => {
  const conversation = {
    modelProvider: "openai",
    modelId: "gpt-5",
    reasoningEffort: null,
    webSearch: null,
  };

  it("remembers nothing for a conversation that never ran on a model", () => {
    expect(
      getHomeChatRememberedSettings({ ...conversation, modelProvider: null, modelId: null }),
    ).toBeNull();
  });

  it("restores Default effort and no web search when the model ran without them", () => {
    expect(getHomeChatRememberedSettings(conversation)).toEqual({
      modelKey: "openai::gpt-5",
      effort: null,
      webSearch: false,
    });
  });

  it("restores the effort and web search the last message ran with", () => {
    expect(
      getHomeChatRememberedSettings({ ...conversation, reasoningEffort: "high", webSearch: true }),
    ).toEqual({ modelKey: "openai::gpt-5", effort: "high", webSearch: true });
  });

  it("drops an effort the picker cannot show", () => {
    expect(
      getHomeChatRememberedSettings({ ...conversation, reasoningEffort: "extreme" })?.effort,
    ).toBeNull();
  });
});

describe("resolving the Home composer model", () => {
  const models = [{ key: "a::one" }, { key: "b::two" }, { key: "c::three" }];

  it("uses the saved model when it is offered", () => {
    expect(resolveHomeChatModel(models, "c::three", "b::two")).toBe(models[2]);
  });

  it("uses the last picked model when the saved one is no longer offered", () => {
    expect(resolveHomeChatModel(models, "z::gone", "b::two")).toBe(models[1]);
  });

  it("uses the first model when neither is offered", () => {
    expect(resolveHomeChatModel(models, "z::gone", "y::gone")).toBe(models[0]);
    expect(resolveHomeChatModel(models, null)).toBe(models[0]);
  });

  it("finds no model when none is offered", () => {
    expect(resolveHomeChatModel([], "a::one", "b::two")).toBeUndefined();
  });
});
