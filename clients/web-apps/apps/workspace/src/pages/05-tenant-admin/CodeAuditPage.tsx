import { Skeleton } from "@avplatform/ui";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import { Suspense, lazy } from "react";

const CodeAudit = lazy(() =>
  import("@/features/05-tenant-admin/code-audit").then((module) => ({
    default: module.CodeAudit,
  })),
);

/**
 * Renders the Code audit page under Tenant Admin.
 * @returns JSX element representing the Code audit page.
 */
export const CodeAuditPage = () => {
  useDocumentTitle("Code audit");

  return (
    <Suspense fallback={<Skeleton className="h-72 w-full rounded-md" />}>
      <CodeAudit />
    </Suspense>
  );
};
