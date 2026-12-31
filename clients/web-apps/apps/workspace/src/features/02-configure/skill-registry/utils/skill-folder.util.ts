import { type SkillScope } from "../contexts/skill-scope.context";
import { SkillFolderDto } from "../dtos/skill-folder.dto";
import { SkillTableDto } from "../dtos/skill-table.dto";

/**
 * A folder with the number of its skills visible on the current page and tab.
 */
export type SkillFolderSummary = {
  folder: SkillFolderDto;
  visibleSkillCount: number;
};

const hideEmptyFolders = (scope: SkillScope, isLibraryView: boolean, activeTab: string | null) =>
  (scope === "space" && isLibraryView) || (scope === "tenant" && activeTab === "platform");

/**
 * Folders available to the current scope and tab before empty folders are hidden.
 */
export const getVisibleSkillFolders = (
  folders: SkillFolderDto[],
  scope: SkillScope,
  activeTab: string | null,
) => {
  if (scope === "platform" || (scope === "tenant" && activeTab === "platform")) {
    return folders.filter((folder) => folder.isGlobal);
  }

  return folders;
};

/**
 * Folders sorted by name with counts of the skills visible on the current page and tab.
 */
export const buildSkillFolderSummaries = (
  folders: SkillFolderDto[],
  skills: SkillTableDto[],
  scope: SkillScope,
  isLibraryView: boolean,
  activeTab: string | null,
): SkillFolderSummary[] => {
  const visibleFolders = getVisibleSkillFolders(folders, scope, activeTab);
  const visibleFolderIds = new Set(visibleFolders.map((folder) => folder.id));
  const counts = new Map<string, number>();

  skills.forEach((skill) => {
    if (skill.folderId && visibleFolderIds.has(skill.folderId)) {
      counts.set(skill.folderId, (counts.get(skill.folderId) ?? 0) + 1);
    }
  });

  const hideEmpty = hideEmptyFolders(scope, isLibraryView, activeTab);

  return [...visibleFolders]
    .map((folder) => ({ folder, visibleSkillCount: counts.get(folder.id) ?? 0 }))
    .filter((summary) => !hideEmpty || summary.visibleSkillCount > 0)
    .sort((first, second) => first.folder.name.localeCompare(second.folder.name));
};

/**
 * Folders whose name or description contains the search text.
 */
export const filterSkillFolderSummaries = (
  summaries: SkillFolderSummary[],
  searchText: string,
): SkillFolderSummary[] => {
  const query = searchText.trim().toLowerCase();
  if (!query) return summaries;

  return summaries.filter(
    ({ folder }) =>
      folder.name.toLowerCase().includes(query) ||
      (folder.description ?? "").toLowerCase().includes(query),
  );
};

/**
 * Whether a folder can hold a skill: platform skills use platform folders only; tenant and
 * custom skills use platform folders or the current tenant's folders.
 */
export const canSkillUseFolder = (
  folder: Pick<SkillFolderDto, "isGlobal">,
  isGlobalPlatformSkill: boolean,
) => !isGlobalPlatformSkill || folder.isGlobal;

/**
 * Skills with no folder, or whose folder is not visible on the current page and tab.
 */
export const isSkillUnfiled = (skill: SkillTableDto, visibleFolderIds: ReadonlySet<string>) =>
  !skill.folderId || !visibleFolderIds.has(skill.folderId);
