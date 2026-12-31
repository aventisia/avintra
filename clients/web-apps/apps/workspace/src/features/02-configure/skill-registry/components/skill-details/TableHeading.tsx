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

import { SCOPE_HEADINGS } from "../../constants";
import { useSkillScope } from "../../contexts/skill-scope.context";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { getSkillListPath } from "../../utils/skill-path.util";

// TODO: This component should be part of data-table components
export const TableHeading = ({ skillName = "Skill Details" }: { skillName?: string }) => {
  const scope = useSkillScope();
  const heading = SCOPE_HEADINGS[scope];
  useDocumentTitle(`${skillName} - ${heading}`);
  const { isLibraryView, activeTab } = useTableTab();
  const listPath = getSkillListPath(scope, isLibraryView, activeTab);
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
