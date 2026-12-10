import { RecordSheetLoading, RecordSheetUnavailable } from "@avplatform/ui/record-sheet";
import { type DialogCrudAction } from "@avplatform/ui/types";
import { PuzzlePieceIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { Navigate } from "react-router-dom";

import { TABLE_TAB_QUERY_PARAM } from "../../constants";
import { useFetchSkills } from "../../hooks/useFetchSkills.hook";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { SkillSource } from "../../types/skill-source.type";
import { SkillCrudForm } from "./SkillCrudForm";
import { SkillGitHubImportForm } from "./SkillGitHubImportForm";
import { SkillSourceSelector } from "./SkillSourceSelector";

interface SkillCrudDialogContentProps {
  crudAction: DialogCrudAction;
  rowId: string;
}

const SkillReadRedirect = ({ rowId }: { rowId: string }) => {
  const { data, isLoading } = useFetchSkills();
  const { isPlatformTab } = useTableTab();
  const name = data?.data.find((item) => item.id === rowId)?.name;
  if (isLoading) return <RecordSheetLoading label="Loading skill..." />;
  if (!name) return <RecordSheetUnavailable Icon={PuzzlePieceIcon} recordLabel="Skill" />;
  return (
    <Navigate
      replace
      to={`/configure/skill-registry/${rowId}?skill=${name}${
        isPlatformTab ? `&${TABLE_TAB_QUERY_PARAM}=platform` : ""
      }`}
    />
  );
};

export const SkillCrudDialogContent = ({ crudAction, rowId }: SkillCrudDialogContentProps) => {
  const [source, setSource] = useState<SkillSource>("custom");

  if (crudAction === "read") return <SkillReadRedirect rowId={rowId} />;
  if (crudAction === "update") return <SkillCrudForm rowId={rowId} crudAction={crudAction} />;
  return (
    <div className="flex flex-col gap-4">
      <SkillSourceSelector source={source} onSelect={setSource} />
      {source === "github" ? (
        <SkillGitHubImportForm />
      ) : (
        <SkillCrudForm rowId={rowId} crudAction={crudAction} />
      )}
    </div>
  );
};
