import { useEffect, useSyncExternalStore } from "react";

import {
  type CorsairIntegrationCatalogEntry,
  getCachedCorsairCatalog,
  loadCorsairCatalog,
  subscribeCorsairCatalog,
} from "../constants/corsair-integration-catalog-loader.util";

function snapshot(): CorsairIntegrationCatalogEntry[] {
  return getCachedCorsairCatalog() ?? [];
}

export const useCorsairCatalog = (): CorsairIntegrationCatalogEntry[] => {
  const entries = useSyncExternalStore(subscribeCorsairCatalog, snapshot, snapshot);
  useEffect(() => {
    loadCorsairCatalog();
  }, []);
  return entries;
};
