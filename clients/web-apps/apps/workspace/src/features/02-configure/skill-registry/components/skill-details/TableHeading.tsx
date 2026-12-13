import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@avplatform/ui/breadcrumb";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import { NavLink } from "react-router-dom";

import { SCOPE_HEADINGS, SKILL_SCOPE_BASE_PATHS, TABLE_TAB_QUERY_PARAM } from "../../constants";
import { useSkillScope } from "../../contexts/skill-scope.context";
import { useTableTab } from "../../hooks/useTableTab.hook";

// TODO: This component should be part of data-table components
export const TableHeading = ({ skillName = "Skill Details" }: { skillName?: string }) => {
  const scope = useSkillScope();
  const heading = SCOPE_HEADINGS[scope];
  useDocumentTitle(`${skillName} - ${heading}`);
  const { isLibraryView, activeTab } = useTableTab();
  // The space scope keeps All/Library tabs and the tenant scope keeps
  // Tenant/Platform tabs, so the back link preserves the tab the row was
  // opened from. The platform scope is single-view.
  const listPath =
    scope === "space" && isLibraryView
      ? `${SKILL_SCOPE_BASE_PATHS[scope]}?${TABLE_TAB_QUERY_PARAM}=platform`
      : scope === "tenant" && activeTab
        ? `${SKILL_SCOPE_BASE_PATHS[scope]}?${TABLE_TAB_QUERY_PARAM}=${activeTab}`
        : SKILL_SCOPE_BASE_PATHS[scope];
  return (
    <h2 className="ml-1 flex w-full items-center truncate text-lg font-medium text-ink">
      <Breadcrumb>
        <BreadcrumbList>
          <BreadcrumbItem>
            <BreadcrumbLink asChild>
              <NavLink to={listPath}>{heading}</NavLink>
            </BreadcrumbLink>
          </BreadcrumbItem>
          <BreadcrumbSeparator />
          <BreadcrumbItem>
            <BreadcrumbPage className="max-w-64 truncate capitalize">{skillName}</BreadcrumbPage>
          </BreadcrumbItem>
        </BreadcrumbList>
      </Breadcrumb>
    </h2>
  );
};
