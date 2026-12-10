import { type ModelProviderEnum } from "@avplatform/ui/enums";

/** A text model the Home composer may offer, without credential names or provider settings. */
export interface HomeChatModelDto {
  /** The type of the external model provider. */
  providerType: ModelProviderEnum;

  /** The identifier of the enabled model. */
  modelId: string;

  /** True when the model runs on the platform's credits. */
  usesPlatformCredits: boolean;
}
