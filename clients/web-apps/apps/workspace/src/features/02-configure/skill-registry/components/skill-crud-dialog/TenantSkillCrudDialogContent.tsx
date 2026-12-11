import { type ComponentProps } from "react";

import { SkillScopeProvider } from "../../contexts/skill-scope.context";
import { SkillCrudDialogContent } from "./SkillCrudDialogContent";

/**
 * Tenant-scope skill dialog content. The global CRUD dialog renders outside
 * the page's scope provider, so this wrapper provides the tenant scope
 * locally (mirrors tenant vault credential dialog content).
 */
export const TenantSkillCrudDialogContent = (
  props: ComponentProps<typeof SkillCrudDialogContent>,
) => (
  <SkillScopeProvider scope="tenant">
    <SkillCrudDialogContent {...props} />
  </SkillScopeProvider>
);
