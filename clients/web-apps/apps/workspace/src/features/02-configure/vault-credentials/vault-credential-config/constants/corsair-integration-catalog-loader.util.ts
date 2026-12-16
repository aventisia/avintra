import { axiosInstance } from "@avplatform/ui/lib";

export type CorsairIntegrationCatalogEntry = {
  pluginId: string;
  pluginIds?: string[];
  providerName: string;
  authModes: Array<{ mode: string }>;
  defaultAuthMode: string;
  icon: string;
  vaultCredentialType: string;
  configFile?: string;
  oauthConfig?: unknown;
};

let cached: CorsairIntegrationCatalogEntry[] | undefined;
let flight: Promise<CorsairIntegrationCatalogEntry[]> | undefined;
const listeners = new Set<() => void>();

function notify(): void {
  for (const listener of listeners) listener();
}

export function subscribeCorsairCatalog(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getCachedCorsairCatalog(): CorsairIntegrationCatalogEntry[] | undefined {
  return cached;
}

async function fetchFromApi(): Promise<CorsairIntegrationCatalogEntry[]> {
  const response = await axiosInstance
    .get<CorsairIntegrationCatalogEntry[]>(
      `${import.meta.env.VITE_WORKSPACE_API_PATH}/cloud-connector/config-file/CorsairIntegrationCatalog.json`,
    )
    .then((res) => res.data);
  if (!Array.isArray(response)) throw new Error("Corsair catalog response is not an array");
  return response;
}

export function loadCorsairCatalog(): Promise<CorsairIntegrationCatalogEntry[]> {
  if (cached) return Promise.resolve(cached);
  if (!flight) {
    flight = fetchFromApi()
      .catch(async () => {
        const module = (await import("./corsair-integration-catalog.json")) as {
          default: CorsairIntegrationCatalogEntry[];
        };
        return (module.default ?? []) as CorsairIntegrationCatalogEntry[];
      })
      .then((entries) => {
        cached = entries;
        notify();
        return entries;
      })
      .finally(() => {
        flight = undefined;
      });
  }
  return flight;
}
