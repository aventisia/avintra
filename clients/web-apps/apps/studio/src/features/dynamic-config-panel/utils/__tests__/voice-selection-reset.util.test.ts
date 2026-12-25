import { describe, expect, it } from "vitest";

import {
  findOfferedLanguage,
  findOfferedVoice,
  getVoiceLanguageUnavailableNote,
  getVoiceModelUnavailableNote,
  getVoiceSelectionReset,
} from "../voice-selection-reset.util";

describe("getVoiceSelectionReset", () => {
  const previous = {
    provider: "openai",
    credential: "platform",
    language: "en-US",
    voice: "alloy",
  };

  it("clears the language and voice when the provider changes", () => {
    expect(
      getVoiceSelectionReset(previous, {
        ...previous,
        provider: "elevenlabs",
      }),
    ).toEqual({
      clearLanguage: true,
      clearVoice: true,
      note: "The language and voice were cleared because the provider changed.",
    });
  });

  it("names only what a provider change actually clears", () => {
    expect(
      getVoiceSelectionReset(
        { ...previous, language: "" },
        { ...previous, provider: "elevenlabs", language: "" },
      ),
    ).toEqual({
      clearLanguage: true,
      clearVoice: true,
      note: "The voice was cleared because the provider changed.",
    });
    expect(
      getVoiceSelectionReset(
        { ...previous, voice: "" },
        { ...previous, provider: "elevenlabs", voice: "" },
      ),
    ).toEqual({
      clearLanguage: true,
      clearVoice: true,
      note: "The language was cleared because the provider changed.",
    });
    expect(
      getVoiceSelectionReset(
        { ...previous, language: "", voice: "" },
        { ...previous, provider: "elevenlabs", language: "", voice: "" },
      ),
    ).toEqual({ clearLanguage: true, clearVoice: true, note: null });
  });

  it("clears the language and voice when the credential changes", () => {
    expect(
      getVoiceSelectionReset(previous, {
        ...previous,
        credential: "customer-key",
      }),
    ).toEqual({
      clearLanguage: true,
      clearVoice: true,
      note: "The language and voice were cleared because the credential changed.",
    });
  });

  it("clears the voice when the language changes", () => {
    expect(getVoiceSelectionReset(previous, { ...previous, language: "fr" })).toEqual({
      clearLanguage: false,
      clearVoice: true,
      note: "The voice was cleared because the language changed.",
    });
  });

  it("leaves a model change for validation against the loaded catalog", () => {
    expect(
      getVoiceSelectionReset(previous, {
        ...previous,
        model: "gpt-4o-mini-tts",
      } as never),
    ).toEqual({ clearLanguage: false, clearVoice: false, note: null });
    expect(getVoiceSelectionReset(previous, { ...previous, voice: "marin" })).toEqual({
      clearLanguage: false,
      clearVoice: false,
      note: null,
    });
  });
});

describe("getVoiceModelUnavailableNote", () => {
  it("names a saved language and voice the loaded catalog no longer offers", () => {
    expect(getVoiceModelUnavailableNote("initial", "en-US", "alloy")).toBe(
      "The language and voice are no longer offered for this model.",
    );
    expect(getVoiceModelUnavailableNote("initial", "en-US", "")).toBe(
      "The language is no longer offered for this model.",
    );
  });

  it("names what a model change cleared", () => {
    expect(getVoiceModelUnavailableNote("model", "en-US", "alloy")).toBe(
      "The language and voice were cleared because the model changed.",
    );
    expect(getVoiceModelUnavailableNote("model", "en-US", "")).toBe(
      "The language was cleared because the model changed.",
    );
  });
});

describe("getVoiceLanguageUnavailableNote", () => {
  it("names a voice the loaded language catalog no longer offers", () => {
    expect(getVoiceLanguageUnavailableNote("initial", "alloy")).toBe(
      "The voice is no longer offered for this language.",
    );
    expect(getVoiceLanguageUnavailableNote("initial", "")).toBeNull();
  });

  it("names the voice a model change cleared", () => {
    expect(getVoiceLanguageUnavailableNote("model", "alloy")).toBe(
      "The voice was cleared because the model changed.",
    );
  });
});

describe("findOfferedLanguage", () => {
  it("matches offered provider language IDs exactly", () => {
    const options = [{ value: "en" }, { value: "fr" }, { value: "en-GB" }];

    expect(findOfferedLanguage(options, "fr")).toBe("fr");
    expect(findOfferedLanguage(options, "fr-FR")).toBeNull();
    expect(findOfferedLanguage(options, "FR")).toBeNull();
    expect(findOfferedLanguage(options, "en-GB")).toBe("en-GB");
    expect(findOfferedLanguage(options, "en-gb")).toBeNull();
    expect(findOfferedLanguage(options, "de")).toBeNull();
  });
});

describe("findOfferedVoice", () => {
  it("matches offered provider voice IDs exactly", () => {
    const options = [{ value: "puck" }, { value: "alloy" }, { value: "voice_abc123" }];

    expect(findOfferedVoice(options, "puck")).toBe("puck");
    expect(findOfferedVoice(options, "Puck")).toBeNull();
    expect(findOfferedVoice(options, "alloy")).toBe("alloy");
    expect(findOfferedVoice(options, "voice_abc123")).toBe("voice_abc123");
    expect(findOfferedVoice(options, "missing")).toBeNull();
  });
});
