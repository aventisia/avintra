import { TableCNSkeleton } from "@avplatform/ui/table-cn";
import { Suspense, lazy } from "react";

// Lazy load the SkillDetailsWorkspace component.
const SkillDetailsWorkspace = lazy(() =>
  import("@/features/02-configure/skill-registry/components/skill-details/SkillDetailsWorkspace").then(
    (module) => ({
      default: module.SkillDetailsWorkspace,
    }),
  ),
);

/**
 * Renders the SkillDetailsPage component.
 */
export const SkillDetailsPage = () => {
  return (
    <Suspense fallback={<TableCNSkeleton />}>
      <SkillDetailsWorkspace />
    </Suspense>
  );
};
