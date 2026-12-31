import { SKILL_SCOPE_BASE_PATHS, TABLE_TAB_QUERY_PARAM } from "../constants";
import { type SkillScope } from "../contexts/skill-scope.context";

const getTabQuery = (scope: SkillScope, isLibraryView: boolean, activeTab: string | null) => {
  if (scope === "space" && isLibraryView) return `?${TABLE_TAB_QUERY_PARAM}=platform`;
  if (scope === "tenant" && activeTab) return `?${TABLE_TAB_QUERY_PARAM}=${activeTab}`;
  return "";
};

/**
 * Path back to the scope's skills list, keeping the tab the page was opened from.
 */
export const getSkillListPath = (
  scope: SkillScope,
  isLibraryView: boolean,
  activeTab: string | null,
) => `${SKILL_SCOPE_BASE_PATHS[scope]}${getTabQuery(scope, isLibraryView, activeTab)}`;

/**
 * Path to a folder page, keeping the tab the folder was opened from.
 */
export const getSkillFolderPath = (
  scope: SkillScope,
  folderId: string,
  isLibraryView: boolean,
  activeTab: string | null,
) =>
  `${SKILL_SCOPE_BASE_PATHS[scope]}/folders/${folderId}${getTabQuery(
    scope,
    isLibraryView,
    activeTab,
  )}`;
