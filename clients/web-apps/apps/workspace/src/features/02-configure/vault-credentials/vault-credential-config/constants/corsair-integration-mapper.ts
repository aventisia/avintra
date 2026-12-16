import { getAppToVaultCredentialName } from "./app-to-vault-credential-name-mapper.constant";
import {
  type CorsairIntegrationCatalogEntry,
  getCachedCorsairCatalog,
} from "./corsair-integration-catalog-loader.util";

type CorsairIntegration = CorsairIntegrationCatalogEntry;

function integrations(): CorsairIntegration[] {
  return (getCachedCorsairCatalog() ?? []) as CorsairIntegration[];
}

const normalizeName = (value: string) => value.toLowerCase().replace(/[^a-z0-9]/g, "");

export function getCorsairIntegration(type: string | undefined): CorsairIntegration | undefined {
  return integrations().find((integration) => integration.vaultCredentialType === type);
}

export function isCorsairCredentialType(type: string | undefined): boolean {
  return Boolean(getCorsairIntegration(type));
}

export function getCorsairPluginIcon(pluginId: string | undefined): string | undefined {
  if (!pluginId) return undefined;
  const all = integrations();
  const byId = new Map(all.map(({ pluginId, icon }) => [pluginId, icon]));
  const byProvider = new Map(
    all.map(({ providerName, icon }) => [normalizeName(providerName), icon]),
  );
  return byId.get(pluginId) ?? byProvider.get(normalizeName(pluginId));
}

export function isCorsairOAuthCredentialType(type: string | undefined): boolean {
  return Boolean(getCorsairIntegration(type)?.authModes.some(({ mode }) => mode === "oauth_2"));
}

export function getCorsairCredentialName(type: string | undefined): string | undefined {
  const integration = getCorsairIntegration(type);
  return integration
    ? (getAppToVaultCredentialName(integration.vaultCredentialType) ??
        `${integration.vaultCredentialType.toLowerCase()}_credentials`)
    : undefined;
}
