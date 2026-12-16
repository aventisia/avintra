import { getCachedCorsairCatalog } from "./corsair-integration-catalog-loader.util";

/**
 * Credential types that require OAuth consent after the credential is saved:
 * providers whose default sign-in method is OAuth and that ship OAuth app settings.
 * Keep this in sync with the backend's MapVaultCredentialTypeToCorsairOAuthPlugin
 * mapping and the Corsair sidecar plugin registry.
 */
export function getOAuthCredentialTypes(): Set<string> {
  const catalog = getCachedCorsairCatalog() ?? [];
  const configured = new Set(
    catalog
      .filter((integration) => integration.oauthConfig)
      .map((integration) => integration.vaultCredentialType),
  );
  return new Set(
    catalog
      .filter(
        (integration) =>
          integration.defaultAuthMode === "oauth_2" &&
          configured.has(integration.vaultCredentialType),
      )
      .map((integration) => integration.vaultCredentialType),
  );
}

/**
 * Returns true when the given credential type triggers an OAuth consent popup.
 */
export function isOAuthCredentialType(type: string | undefined): boolean {
  return Boolean(type && getOAuthCredentialTypes().has(type as string));
}
