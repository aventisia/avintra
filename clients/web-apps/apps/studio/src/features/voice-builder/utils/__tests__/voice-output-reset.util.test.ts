import { describe, expect, it } from "vitest";

import { getVoiceOutputReset } from "../voice-output-reset.util";

describe("getVoiceOutputReset", () => {
  const previous = {
    provider: "openai",
    language: "en-US",
    model: "gpt-4o-mini-tts",
    credential: "platform",
    voice: "alloy",
  };
  const voices = [{ label: "Alloy", value: "alloy" }];

  it("clears the language and voice when the provider changes", () => {
    expect(
      getVoiceOutputReset(
        previous,
        { ...previous, provider: "elevenlabs", model: "eleven_multilingual_v2" },
        voices,
      ),
    ).toEqual({
      clearLanguage: true,
      clearVoice: true,
      note: "The language and voice were cleared because the provider changed.",
    });
  });

  it("clears the voice when the language changes", () => {
    expect(getVoiceOutputReset(previous, { ...previous, language: "fr-FR" }, voices)).toEqual({
      clearLanguage: false,
      clearVoice: true,
      note: "The voice was cleared because the language changed.",
    });
  });

  it("clears a voice the new model does not offer and names the model", () => {
    expect(
      getVoiceOutputReset(previous, { ...previous, model: "gpt-4o-audio" }, [
        { label: "Marin", value: "marin" },
      ]),
    ).toEqual({
      clearLanguage: false,
      clearVoice: true,
      note: "The voice was cleared because the model changed.",
    });
  });

  it("keeps a voice the new model still offers", () => {
    expect(getVoiceOutputReset(previous, { ...previous, model: "gpt-4o-audio" }, voices)).toEqual({
      clearLanguage: false,
      clearVoice: false,
      note: null,
    });
  });

  it("clears a voice the new credential does not offer and names the credential", () => {
    expect(
      getVoiceOutputReset(previous, { ...previous, credential: "customer-key" }, [
        { label: "Marin", value: "marin" },
      ]),
    ).toEqual({
      clearLanguage: false,
      clearVoice: true,
      note: "The voice was cleared because the credential changed.",
    });
  });

  it("does nothing when only the caller picks another voice", () => {
    expect(
      getVoiceOutputReset(previous, { ...previous, voice: "marin" }, [
        { label: "Alloy", value: "alloy" },
        { label: "Marin", value: "marin" },
      ]),
    ).toEqual({ clearLanguage: false, clearVoice: false, note: null });
  });
});
