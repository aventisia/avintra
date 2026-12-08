import { TenantModelProviderDto } from "../dtos/model-provider-dto";

/**
 * Builds the save payload that flips a provider on or off and keeps everything else as stored.
 * `credentialName` is left out so the server keeps the stored credential instead of re-resolving it
 * by name, and an empty enabled-model list is left out so the server rebuilds it from the ids.
 */
export const buildProviderDisabledPayload = (
  config: TenantModelProviderDto,
  isDisabled: boolean,
): TenantModelProviderDto => ({
  id: config.id,
  providerType: config.providerType,
  credentialId: config.credentialId,
  providerUrl: config.providerUrl,
  enabledModelIds: config.enabledModelIds,
  enabledModels: config.enabledModels?.length ? config.enabledModels : undefined,
  isDisabled,
});

/** Returns the providers with one provider's `isDisabled` replaced. */
export const withProviderDisabled = (
  providers: TenantModelProviderDto[],
  providerType: TenantModelProviderDto["providerType"],
  isDisabled: boolean,
) => providers.map((p) => (p.providerType === providerType ? { ...p, isDisabled } : p));
