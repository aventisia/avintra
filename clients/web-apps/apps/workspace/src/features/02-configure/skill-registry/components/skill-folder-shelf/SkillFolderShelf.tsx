import { cn } from "@avplatform/ui/lib";

import { useSkillScope } from "../../contexts/skill-scope.context";
import { SkillFolderSummary } from "../../utils/skill-folder.util";
import { NewSkillFolderTile } from "./NewSkillFolderTile";
import { SkillFolderTile } from "./SkillFolderTile";

type SkillFolderShelfProps = {
  summaries: SkillFolderSummary[];
  searchText: string;
  canManageFolders: boolean;
};

/**
 * Folders section of a skills page. It stays outside the skills paging so every folder is a
 * visible drop target.
 */
export const SkillFolderShelf = ({
  summaries,
  searchText,
  canManageFolders,
}: SkillFolderShelfProps) => {
  const scope = useSkillScope();
  const isSearching = searchText.trim() !== "";

  if (summaries.length === 0 && (isSearching || !canManageFolders)) return null;

  return (
    <section aria-label="Folders">
      <ul className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
        {summaries.map((summary) => (
          <li key={summary.folder.id}>
            <SkillFolderTile
              summary={summary}
              searchText={searchText}
              canManageFolder={
                canManageFolders &&
                (scope === "platform" ? summary.folder.isGlobal : !summary.folder.isGlobal)
              }
            />
          </li>
        ))}
        {canManageFolders && !isSearching && (
          <li className={cn(summaries.length === 0 && "col-span-full")}>
            <NewSkillFolderTile isFirstFolder={summaries.length === 0} />
          </li>
        )}
      </ul>
    </section>
  );
};
