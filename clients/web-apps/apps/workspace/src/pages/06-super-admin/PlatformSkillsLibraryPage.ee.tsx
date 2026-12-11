import { TableCNSkeleton } from "@avplatform/ui/table-cn";
import { Suspense, lazy } from "react";

import { SkillScopeProvider } from "@/features/02-configure/skill-registry/contexts/skill-scope.context";

const SkillTable = lazy(() =>
  import("@/features/02-configure/skill-registry/components/SkillTable").then((module) => ({
    default: module.SkillTable,
  })),
);

/**
 * Renders the platform-level skills library page under Multi-tenant console.
 */
export const PlatformSkillsLibraryPage = () => (
  <SkillScopeProvider scope="platform">
    <Suspense fallback={<TableCNSkeleton />}>
      <SkillTable />
    </Suspense>
  </SkillScopeProvider>
);
