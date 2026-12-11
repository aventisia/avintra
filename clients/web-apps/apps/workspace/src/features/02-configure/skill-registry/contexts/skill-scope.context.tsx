import { type ReactNode, createContext, useContext } from "react";

export type SkillScope = "space" | "tenant" | "platform";

const SkillScopeContext = createContext<SkillScope>("space");

/**
 * Selects whether the skill registry components work on space-level custom
 * skills, tenant-level library skills, or platform-level library skills.
 */
export const SkillScopeProvider = ({
  scope,
  children,
}: {
  scope: SkillScope;
  children: ReactNode;
}) => <SkillScopeContext.Provider value={scope}>{children}</SkillScopeContext.Provider>;

export const useSkillScope = () => useContext(SkillScopeContext);
