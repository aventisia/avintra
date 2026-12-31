import { CaretRightIcon } from "@phosphor-icons/react";
import { NavLink } from "react-router-dom";

import { SCOPE_HEADINGS } from "../../constants";
import { useSkillScope } from "../../contexts/skill-scope.context";
import { SkillFolderDto } from "../../dtos/skill-folder.dto";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { getSkillListPath } from "../../utils/skill-path.util";

/**
 * "Skills › folder" trail; the list link keeps the tab the folder was opened from.
 */
export const SkillFolderBreadcrumb = ({ folder }: { folder: SkillFolderDto }) => {
  const scope = useSkillScope();
  const { isLibraryView, activeTab } = useTableTab();
  const listPath = getSkillListPath(scope, isLibraryView, activeTab);

  return (
    <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1">
      <NavLink
        to={listPath}
        className="rounded-md px-1.5 py-0.5 text-lg font-medium text-muted-foreground outline-none outline-offset-2 transition hover:text-ink focus-visible:ring-2 focus-visible:ring-focus"
      >
        {SCOPE_HEADINGS[scope]}
      </NavLink>
      <CaretRightIcon className="size-4 shrink-0 text-muted-foreground" />
      <span className="truncate rounded-md px-1.5 py-0.5 text-lg font-medium text-ink">
        {folder.name}
      </span>
    </nav>
  );
};
