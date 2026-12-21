import { ModelProviderEnum } from "@avplatform/ui/enums";

/** The effective Dictation settings for Home chat, as returned to any workspace member. */
export interface TenantDictationSettingsDto {
  /** Whether Home chat shows the Dictate button. */
  enabled: boolean;

  /** The provider type of the effective speech-to-text model. */
  providerType: ModelProviderEnum;

  /** The LiteLLM provider name the speech request is sent to. */
  provider: string;

  /** The canonical identifier of the effective speech-to-text model. */
  modelId: string;

  /** The name of the active vault credential the request is sent with; null on platform credits. */
  credentialName: string | null;

  /** Whether the effective model runs on platform credits. */
  usesPlatformCredits: boolean;

  /** The provider type of the saved Dictation choice, even when it is not in effect. */
  savedProviderType: ModelProviderEnum | null;

  /** The normalized identifier of the saved Dictation model, even when it is not in effect. */
  savedModelId: string | null;

  /** Whether the saved Dictation choice uses the platform model on platform credits. */
  savedUsesPlatformCredits: boolean | null;

  /** Whether a saved Dictation choice is in effect; null when no choice is saved. */
  savedChoiceInEffect: boolean | null;

  /** Why a saved Dictation choice is not in effect, when it has fallen back. */
  warning: string | null;
}

/** The effective Read aloud settings for Home chat, as returned to any workspace member. */
export interface TenantReadAloudSettingsDto {
  /** Whether Home chat shows the Read aloud button. */
  enabled: boolean;

  /** The provider type of the effective text-to-speech model; null for the browser voice. */
  providerType: ModelProviderEnum | null;

  /** The LiteLLM provider name the speech request is sent to; null for the browser voice. */
  provider: string | null;

  /** The canonical identifier of the effective text-to-speech model; null for the browser voice. */
  modelId: string | null;

  /** The name of the active vault credential the request is sent with; null for the browser voice. */
  credentialName: string | null;

  /** The optional provider voice identifier; null uses the provider's default voice. */
  voiceId: string | null;

  /** The provider type of the saved Read aloud model, even when it is not in effect. */
  savedProviderType: ModelProviderEnum | null;

  /** The normalized identifier of the saved Read aloud model, even when it is not in effect. */
  savedModelId: string | null;

  /** The saved Read aloud voice identifier, even when the saved model is not in effect. */
  savedVoiceId: string | null;

  /** Whether a saved Read aloud model choice is in effect; null when browser voice is used. */
  savedChoiceInEffect: boolean | null;

  /** Why a saved Read aloud model choice is not in effect, when it has fallen back. */
  warning: string | null;
}

/** The effective Home chat voice settings for the current workspace member. */
export interface TenantVoiceSettingsDto {
  dictation: TenantDictationSettingsDto;
  readAloud: TenantReadAloudSettingsDto;
}

/** The Dictation settings a tenant admin saves. */
export interface TenantDictationSettingsUpdateDto {
  enabled: boolean;
  usesPlatformCredits: boolean;
  providerType?: ModelProviderEnum | null;
  modelId?: string | null;
}

/** The Read aloud settings a tenant admin saves. Null provider and model mean the browser voice. */
export interface TenantReadAloudSettingsUpdateDto {
  enabled: boolean;
  providerType?: ModelProviderEnum | null;
  modelId?: string | null;
  voiceId?: string | null;
}

/** The update body sent to the tenant voice settings endpoint. */
export interface TenantVoiceSettingsUpdateDto {
  dictation: TenantDictationSettingsUpdateDto;
  readAloud: TenantReadAloudSettingsUpdateDto;
}
