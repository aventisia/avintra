import { ModelProviderEnum } from "@avplatform/ui/enums";

export const MODEL_PROVIDERS_ROUTE = "/tenant/model-providers";

/** The address of one provider's page; the provider is the lowercase provider value. */
export const getModelProviderRoute = (providerValue: ModelProviderEnum) =>
  `${MODEL_PROVIDERS_ROUTE}/${providerValue.toLowerCase()}`;
