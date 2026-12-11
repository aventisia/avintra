import { type ComponentProps } from "react";

import { SkillScopeProvider } from "../../contexts/skill-scope.context";
import { SkillCrudDialogContent } from "./SkillCrudDialogContent";

/**
 * Platform-scope skill dialog content. The global CRUD dialog renders outside
 * the page's scope provider, so this wrapper provides the platform scope
 * locally (mirrors platform vault credential dialog content).
 */
export const PlatformSkillCrudDialogContent = (
  props: ComponentProps<typeof SkillCrudDialogContent>,
) => (
  <SkillScopeProvider scope="platform">
    <SkillCrudDialogContent {...props} />
  </SkillScopeProvider>
);
