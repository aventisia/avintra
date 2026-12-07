import { TableCNSkeleton } from "@avplatform/ui/table-cn";
import { Suspense, lazy } from "react";

// Lazy load the ModelProviderPage component.
const ModelProviderPage = lazy(() =>
  import("@/features/05-tenant-admin/model-providers/components/ModelProviderPage").then(
    (module) => ({ default: module.ModelProviderPage }),
  ),
);

/**
 * Renders one model provider's page under Tenant Admin > Models.
 * @returns JSX element representing the provider page.
 */
export const ModelProviderDetailPage = () => (
  <Suspense fallback={<TableCNSkeleton />}>
    <ModelProviderPage />
  </Suspense>
);
