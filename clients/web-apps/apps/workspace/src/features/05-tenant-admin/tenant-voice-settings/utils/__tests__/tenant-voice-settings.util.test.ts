// @vitest-environment jsdom
import { ModelCapabilityEnum, ModelProviderEnum } from "@avplatform/ui/enums";
import { describe, expect, it } from "vitest";

import { RECOMMENDED_VOICE_MODELS } from "../../constants/recommended-voice-models.constant";
import { TenantVoiceSettingsDto } from "../../dtos/tenant-voice-settings.dto";
import {
  BROWSER_VOICE_CHOICE,
  PLATFORM_DICTATION_CHOICE,
  buildVoiceDraft,
  buildVoiceModelOptions,
  buildVoiceSettingsUpdatePayload,
  isVoiceDraftDirty,
  toVoiceModelId,
} from "../tenant-voice-settings.util";

const settings: TenantVoiceSettingsDto = {
  dictation: {
    enabled: true,
    providerType: ModelProviderEnum.OpenAI,
    provider: "openai",
    modelId: "gpt-4o-mini-transcribe",
    credentialName: "team-key",
    usesPlatformCredits: false,
    savedProviderType: ModelProviderEnum.OpenAI,
    savedModelId: "gpt-4o-mini-transcribe",
    savedUsesPlatformCredits: false,
    savedChoiceInEffect: true,
    warning: null,
  },
  readAloud: {
    enabled: true,
    providerType: null,
    provider: null,
    modelId: null,
    credentialName: null,
    voiceId: null,
    savedProviderType: null,
    savedModelId: null,
    savedVoiceId: null,
    savedChoiceInEffect: null,
    warning: null,
  },
};

const staleSettings: TenantVoiceSettingsDto = {
  dictation: {
    enabled: true,
    providerType: ModelProviderEnum.ElevenLabs,
    provider: "elevenlabs",
    modelId: "scribe_v2",
    credentialName: null,
    usesPlatformCredits: true,
    savedProviderType: ModelProviderEnum.OpenAI,
    savedModelId: "gpt-4o-mini-transcribe",
    savedUsesPlatformCredits: false,
    savedChoiceInEffect: false,
    warning: "Saved Dictation model is not in effect.",
  },
  readAloud: {
    enabled: true,
    providerType: null,
    provider: null,
    modelId: null,
    credentialName: null,
    voiceId: null,
    savedProviderType: ModelProviderEnum.OpenAI,
    savedModelId: "gpt-4o-mini-tts",
    savedVoiceId: "alloy",
    savedChoiceInEffect: false,
    warning: "Saved Read aloud model is not in effect.",
  },
};

describe("RECOMMENDED_VOICE_MODELS", () => {
  it("recommends OpenAI and ElevenLabs speech models for Dictation and Read aloud", () => {
    expect(RECOMMENDED_VOICE_MODELS).toEqual([
      {
        capability: ModelCapabilityEnum.Stt,
        providerType: ModelProviderEnum.OpenAI,
        modelId: "gpt-4o-mini-transcribe",
      },
      {
        capability: ModelCapabilityEnum.Stt,
        providerType: ModelProviderEnum.ElevenLabs,
        modelId: "scribe_v2",
      },
      {
        capability: ModelCapabilityEnum.Tts,
        providerType: ModelProviderEnum.OpenAI,
        modelId: "gpt-4o-mini-tts",
      },
      {
        capability: ModelCapabilityEnum.Tts,
        providerType: ModelProviderEnum.ElevenLabs,
        modelId: "eleven_multilingual_v2",
      },
    ]);
  });
});

describe("toVoiceModelId", () => {
  it("strips the provider prefix and legacy token limit suffix", () => {
    expect(toVoiceModelId(ModelProviderEnum.OpenAI, "openai/gpt-4o-mini-tts")).toBe(
      "gpt-4o-mini-tts",
    );
    expect(toVoiceModelId(ModelProviderEnum.Google, "google/gemini-2.5-flash/1048576")).toBe(
      "gemini-2.5-flash",
    );
    expect(toVoiceModelId(ModelProviderEnum.ElevenLabs, "scribe_v2")).toBe("scribe_v2");
  });

  it("strips Gemini, Vertex and multiword provider prefixes", () => {
    expect(toVoiceModelId(ModelProviderEnum.Google, "googlegemini/gemini-2.5-flash")).toBe(
      "gemini-2.5-flash",
    );
    expect(toVoiceModelId(ModelProviderEnum.VertexAi, "vertex_ai/gemini-2.5-flash")).toBe(
      "gemini-2.5-flash",
    );
    expect(toVoiceModelId(ModelProviderEnum.AzureAi, "azure_ai/whisper-large")).toBe(
      "whisper-large",
    );
    expect(toVoiceModelId(ModelProviderEnum.AmazonNova, "amazon_nova/sonic")).toBe("sonic");
    expect(toVoiceModelId(ModelProviderEnum.OllamaCloud, "ollamacloud/voice-1")).toBe("voice-1");
    expect(
      toVoiceModelId(
        ModelProviderEnum.TextCompletionCodestral,
        "text-completion-codestral/voice-1",
      ),
    ).toBe("voice-1");
  });
});

describe("buildVoiceModelOptions", () => {
  const models = [
    {
      providerType: ModelProviderEnum.OpenAI,
      modelId: "gpt-4o-mini",
      capability: ModelCapabilityEnum.Text,
    },
    {
      providerType: ModelProviderEnum.OpenAI,
      modelId: "openai/gpt-4o-mini-transcribe",
      capability: ModelCapabilityEnum.Stt,
    },
    {
      providerType: ModelProviderEnum.OpenAI,
      modelId: "gpt-4o-mini-transcribe",
      capability: ModelCapabilityEnum.Stt,
    },
    {
      providerType: ModelProviderEnum.ElevenLabs,
      modelId: "scribe_v2",
      capability: ModelCapabilityEnum.Stt,
    },
    {
      providerType: ModelProviderEnum.ElevenLabs,
      modelId: "custom_stt",
      capability: ModelCapabilityEnum.Stt,
    },
    {
      providerType: ModelProviderEnum.OpenAI,
      modelId: "gpt-4o-mini-tts",
      capability: ModelCapabilityEnum.Tts,
    },
  ];

  it("lists only the requested capability and marks recommended models", () => {
    const options = buildVoiceModelOptions(models, ModelCapabilityEnum.Stt);
    expect(options.map((option) => option.value)).toEqual([
      "ElevenLabs::scribe_v2",
      "OpenAI::gpt-4o-mini-transcribe",
      "ElevenLabs::custom_stt",
    ]);
    expect(options.filter((option) => option.recommended).map((option) => option.modelId)).toEqual([
      "scribe_v2",
      "gpt-4o-mini-transcribe",
    ]);
  });

  it("offers non-recommended enabled models too", () => {
    const options = buildVoiceModelOptions(models, ModelCapabilityEnum.Tts);
    expect(options).toHaveLength(1);
    expect(options[0]).toMatchObject({
      value: "OpenAI::gpt-4o-mini-tts",
      providerLabel: "OpenAI",
      recommended: true,
    });
  });

  it("normalizes backend PascalCase and multiword provider names", () => {
    const backendModels = [
      {
        providerType: "AzureAi" as unknown as ModelProviderEnum,
        modelId: "azure_ai/whisper-large",
        capability: ModelCapabilityEnum.Stt,
      },
      {
        providerType: "A2aAgent" as unknown as ModelProviderEnum,
        modelId: "a2a_agent/voice",
        capability: ModelCapabilityEnum.Stt,
      },
      {
        providerType: "AwsPolly" as unknown as ModelProviderEnum,
        modelId: "aws_polly/neural",
        capability: ModelCapabilityEnum.Tts,
      },
      {
        providerType: "VertexAi" as unknown as ModelProviderEnum,
        modelId: "vertex_ai/gemini-tts",
        capability: ModelCapabilityEnum.Tts,
      },
      {
        providerType: "AmazonNova" as unknown as ModelProviderEnum,
        modelId: "amazon_nova/sonic",
        capability: ModelCapabilityEnum.Tts,
      },
      {
        providerType: "NanoGpt" as unknown as ModelProviderEnum,
        modelId: "nano-gpt/voice",
        capability: ModelCapabilityEnum.Tts,
      },
      {
        providerType: "OllamaCloud" as unknown as ModelProviderEnum,
        modelId: "ollamacloud/voice",
        capability: ModelCapabilityEnum.Tts,
      },
      {
        providerType: "TextCompletionCodestral" as unknown as ModelProviderEnum,
        modelId: "text-completion-codestral/voice",
        capability: ModelCapabilityEnum.Tts,
      },
      {
        providerType: "Gemini" as unknown as ModelProviderEnum,
        modelId: "googlegemini/gemini-2.5-flash",
        capability: ModelCapabilityEnum.Tts,
      },
    ];

    const stt = buildVoiceModelOptions(backendModels, ModelCapabilityEnum.Stt);
    expect(stt.map((option) => option.value).sort()).toEqual([
      "a2a_agent::voice",
      "azure_ai::whisper-large",
    ]);
    expect(stt.find((option) => option.value === "azure_ai::whisper-large")).toMatchObject({
      providerType: ModelProviderEnum.AzureAi,
      providerLabel: "AzureAi",
    });

    const tts = buildVoiceModelOptions(backendModels, ModelCapabilityEnum.Tts);
    expect(Object.fromEntries(tts.map((option) => [option.providerLabel, option.value]))).toEqual({
      AwsPolly: "aws_polly::neural",
      VertexAi: "vertex_ai::gemini-tts",
      AmazonNova: "amazon_nova::sonic",
      NanoGpt: "nano-gpt::voice",
      "Ollama Cloud": "OllamaCloud::voice",
      TextCompletionCodestral: "text-completion-codestral::voice",
      Google: "Gemini::gemini-2.5-flash",
    });
  });
});

describe("buildVoiceDraft", () => {
  it("uses the platform model and browser voice when nothing is saved", () => {
    const draft = buildVoiceDraft({
      dictation: {
        ...settings.dictation,
        providerType: ModelProviderEnum.ElevenLabs,
        provider: "elevenlabs",
        modelId: "scribe_v2",
        credentialName: null,
        usesPlatformCredits: true,
        savedProviderType: null,
        savedModelId: null,
        savedUsesPlatformCredits: null,
        savedChoiceInEffect: null,
      },
      readAloud: { ...settings.readAloud, savedChoiceInEffect: null },
    });
    expect(draft).toEqual({
      dictationEnabled: true,
      dictationChoice: PLATFORM_DICTATION_CHOICE,
      dictationSavedChoice: null,
      readAloudEnabled: true,
      readAloudChoice: BROWSER_VOICE_CHOICE,
      readAloudSavedChoice: null,
      readAloudVoiceId: null,
      readAloudSavedVoiceId: null,
    });
  });

  it("keeps the saved model choices and Read aloud voice", () => {
    const draft = buildVoiceDraft({
      dictation: settings.dictation,
      readAloud: {
        enabled: false,
        providerType: ModelProviderEnum.ElevenLabs,
        provider: "elevenlabs",
        modelId: "eleven_multilingual_v2",
        credentialName: "team-key",
        voiceId: "voice-1",
        savedProviderType: ModelProviderEnum.ElevenLabs,
        savedModelId: "eleven_multilingual_v2",
        savedVoiceId: "voice-1",
        savedChoiceInEffect: true,
        warning: null,
      },
    });
    expect(draft).toEqual({
      dictationEnabled: true,
      dictationChoice: "OpenAI::gpt-4o-mini-transcribe",
      dictationSavedChoice: null,
      readAloudEnabled: false,
      readAloudChoice: "ElevenLabs::eleven_multilingual_v2",
      readAloudSavedChoice: null,
      readAloudVoiceId: "voice-1",
      readAloudSavedVoiceId: null,
    });
  });

  it("shows effective fallbacks while keeping hidden saved choices for a warning", () => {
    expect(buildVoiceDraft(staleSettings)).toEqual({
      dictationEnabled: true,
      dictationChoice: PLATFORM_DICTATION_CHOICE,
      dictationSavedChoice: "OpenAI::gpt-4o-mini-transcribe",
      readAloudEnabled: true,
      readAloudChoice: BROWSER_VOICE_CHOICE,
      readAloudSavedChoice: "OpenAI::gpt-4o-mini-tts",
      readAloudVoiceId: null,
      readAloudSavedVoiceId: "alloy",
    });
  });
});

describe("isVoiceDraftDirty", () => {
  const saved = buildVoiceDraft(settings);

  it("is false for an identical draft", () => {
    expect(isVoiceDraftDirty(saved, { ...saved })).toBe(false);
  });

  it("is true when a switch, choice, voice, or hidden saved choice changes", () => {
    expect(isVoiceDraftDirty(saved, { ...saved, dictationEnabled: false })).toBe(true);
    expect(isVoiceDraftDirty(saved, { ...saved, readAloudEnabled: false })).toBe(true);
    expect(isVoiceDraftDirty(saved, { ...saved, dictationChoice: PLATFORM_DICTATION_CHOICE })).toBe(
      true,
    );
    expect(isVoiceDraftDirty(saved, { ...saved, readAloudChoice: "OpenAI::gpt-4o-mini-tts" })).toBe(
      true,
    );
    expect(isVoiceDraftDirty(saved, { ...saved, readAloudVoiceId: "voice-2" })).toBe(true);

    const stale = buildVoiceDraft(staleSettings);
    expect(isVoiceDraftDirty(stale, { ...stale, readAloudEnabled: false })).toBe(true);
    expect(isVoiceDraftDirty(stale, { ...stale, dictationSavedChoice: null })).toBe(true);
    expect(isVoiceDraftDirty(stale, { ...stale, readAloudSavedVoiceId: null })).toBe(true);
  });
});

describe("buildVoiceSettingsUpdatePayload", () => {
  const saved = buildVoiceDraft(settings);

  it("sends the platform model for Dictation and the browser voice for Read aloud", () => {
    const payload = buildVoiceSettingsUpdatePayload({
      ...saved,
      dictationEnabled: false,
      dictationChoice: PLATFORM_DICTATION_CHOICE,
      readAloudEnabled: false,
    });
    expect(payload).toEqual({
      dictation: {
        enabled: false,
        usesPlatformCredits: true,
        providerType: null,
        modelId: null,
      },
      readAloud: {
        enabled: false,
        providerType: null,
        modelId: null,
        voiceId: null,
      },
    });
  });

  it("sends the chosen workspace models and keeps the Read aloud voice", () => {
    const payload = buildVoiceSettingsUpdatePayload({
      ...saved,
      readAloudChoice: "ElevenLabs::eleven_multilingual_v2",
      readAloudVoiceId: "voice-1",
    });
    expect(payload).toEqual({
      dictation: {
        enabled: true,
        usesPlatformCredits: false,
        providerType: ModelProviderEnum.OpenAI,
        modelId: "gpt-4o-mini-transcribe",
      },
      readAloud: {
        enabled: true,
        providerType: ModelProviderEnum.ElevenLabs,
        modelId: "eleven_multilingual_v2",
        voiceId: "voice-1",
      },
    });
  });

  it("sends hidden saved choices and voice unchanged through edits to other controls", () => {
    const stale = buildVoiceDraft(staleSettings);
    const payload = buildVoiceSettingsUpdatePayload({
      ...stale,
      dictationEnabled: false,
      readAloudEnabled: false,
    });
    expect(payload).toEqual({
      dictation: {
        enabled: false,
        usesPlatformCredits: false,
        providerType: ModelProviderEnum.OpenAI,
        modelId: "gpt-4o-mini-transcribe",
      },
      readAloud: {
        enabled: false,
        providerType: ModelProviderEnum.OpenAI,
        modelId: "gpt-4o-mini-tts",
        voiceId: "alloy",
      },
    });
  });

  it("sends a new selection when an admin explicitly changes one section's model picker", () => {
    const stale = buildVoiceDraft(staleSettings);
    const payload = buildVoiceSettingsUpdatePayload({
      ...stale,
      dictationChoice: "ElevenLabs::scribe_v2",
      dictationSavedChoice: null,
      readAloudChoice: "ElevenLabs::eleven_multilingual_v2",
      readAloudSavedChoice: null,
      readAloudSavedVoiceId: null,
      readAloudVoiceId: null,
    });
    expect(payload).toEqual({
      dictation: {
        enabled: true,
        usesPlatformCredits: false,
        providerType: ModelProviderEnum.ElevenLabs,
        modelId: "scribe_v2",
      },
      readAloud: {
        enabled: true,
        providerType: ModelProviderEnum.ElevenLabs,
        modelId: "eleven_multilingual_v2",
        voiceId: null,
      },
    });
  });

  it("keeps a hidden stale choice when the admin only changes the other section's picker", () => {
    const stale = buildVoiceDraft(staleSettings);
    const payload = buildVoiceSettingsUpdatePayload({
      ...stale,
      readAloudChoice: "ElevenLabs::eleven_multilingual_v2",
      readAloudSavedChoice: null,
      readAloudSavedVoiceId: null,
      readAloudVoiceId: null,
    });
    expect(payload?.dictation).toEqual({
      enabled: true,
      usesPlatformCredits: false,
      providerType: ModelProviderEnum.OpenAI,
      modelId: "gpt-4o-mini-transcribe",
    });
    expect(payload?.readAloud).toEqual({
      enabled: true,
      providerType: ModelProviderEnum.ElevenLabs,
      modelId: "eleven_multilingual_v2",
      voiceId: null,
    });
  });

  it("sends backend enum names for multiword providers", () => {
    const payload = buildVoiceSettingsUpdatePayload({
      dictationEnabled: true,
      dictationChoice: "azure_ai::whisper-large",
      dictationSavedChoice: null,
      readAloudEnabled: true,
      readAloudChoice: "text-completion-codestral::voice-1",
      readAloudSavedChoice: null,
      readAloudVoiceId: "voice-1",
      readAloudSavedVoiceId: null,
    });
    expect(payload).toEqual({
      dictation: {
        enabled: true,
        usesPlatformCredits: false,
        providerType: "AzureAi",
        modelId: "whisper-large",
      },
      readAloud: {
        enabled: true,
        providerType: "TextCompletionCodestral",
        modelId: "voice-1",
        voiceId: "voice-1",
      },
    });
  });

  it("accepts backend enum names in saved choices and sends them back", () => {
    const payload = buildVoiceSettingsUpdatePayload({
      dictationEnabled: true,
      dictationChoice: "Gemini::gemini-2.5-flash",
      dictationSavedChoice: null,
      readAloudEnabled: true,
      readAloudChoice: "A2aAgent::voice-1",
      readAloudSavedChoice: null,
      readAloudVoiceId: null,
      readAloudSavedVoiceId: null,
    });
    expect(payload).toEqual({
      dictation: {
        enabled: true,
        usesPlatformCredits: false,
        providerType: "Gemini",
        modelId: "gemini-2.5-flash",
      },
      readAloud: {
        enabled: true,
        providerType: "A2aAgent",
        modelId: "voice-1",
        voiceId: null,
      },
    });
  });

  it("returns null for an unreadable model choice", () => {
    expect(buildVoiceSettingsUpdatePayload({ ...saved, dictationChoice: "broken" })).toBeNull();
  });
});
