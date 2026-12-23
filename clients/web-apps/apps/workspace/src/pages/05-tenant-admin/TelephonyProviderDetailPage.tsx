import { TableCNSkeleton } from "@avplatform/ui/table-cn";
import { Suspense, lazy } from "react";

const TelephonyProviderPage = lazy(() =>
  import("@/features/05-tenant-admin/voice-telephony").then((module) => ({
    default: module.TelephonyProviderPage,
  })),
);

/**
 * Renders one telephony provider's configuration page under Tenant Admin > Telephony.
 * @returns JSX element representing the provider page.
 */
export const TelephonyProviderDetailPage = () => (
  <Suspense fallback={<TableCNSkeleton />}>
    <TelephonyProviderPage />
  </Suspense>
);
