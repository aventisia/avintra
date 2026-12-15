import { TableCNSkeleton } from "@avplatform/ui/table-cn";
import { Suspense, lazy } from "react";

import type { ToolDetailsPageProps } from "@/features/02-configure/tools/components/tool-details/ToolDetailsPage";

const ToolDetails = lazy(() =>
  import("@/features/02-configure/tools/components/tool-details/ToolDetailsPage").then(
    (module) => ({
      default: module.ToolDetailsPage,
    }),
  ),
);

/**
 * Renders the ToolDetailsPage component.
 */
export const ToolDetailsPage = (props: ToolDetailsPageProps) => {
  return (
    <Suspense fallback={<TableCNSkeleton />}>
      <ToolDetails {...props} />
    </Suspense>
  );
};
