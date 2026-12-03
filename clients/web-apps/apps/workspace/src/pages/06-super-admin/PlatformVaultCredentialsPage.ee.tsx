import { TableCNSkeleton } from "@avplatform/ui/table-cn";
import { Suspense, lazy } from "react";

import { VaultCredentialScopeProvider } from "@/features/02-configure/vault-credentials/contexts/vault-credential-scope.context";

const VaultCredentialTable = lazy(() =>
  import("@/features/02-configure/vault-credentials/components/VaultCredentialTable").then(
    (module) => ({ default: module.VaultCredentialTable }),
  ),
);

/**
 * Renders the platform-level credentials page under Multi-tenant console.
 */
export const PlatformVaultCredentialsPage = () => (
  <VaultCredentialScopeProvider scope="platform">
    <Suspense fallback={<TableCNSkeleton />}>
      <VaultCredentialTable />
    </Suspense>
  </VaultCredentialScopeProvider>
);
