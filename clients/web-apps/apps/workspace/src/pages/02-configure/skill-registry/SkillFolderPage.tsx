import { TableCNSkeleton } from "@avplatform/ui/table-cn";
import { Suspense, lazy } from "react";
import { useParams } from "react-router-dom";

const SkillTable = lazy(() =>
  import("@/features/02-configure/skill-registry/components/SkillTable").then((module) => ({
    default: module.SkillTable,
  })),
);

/**
 * Renders the skills of one folder; switching folders starts a fresh list.
 */
export const SkillFolderPage = () => {
  const { folderId = "" } = useParams();

  return (
    <Suspense fallback={<TableCNSkeleton />}>
      <SkillTable key={folderId} folderId={folderId} />
    </Suspense>
  );
};
