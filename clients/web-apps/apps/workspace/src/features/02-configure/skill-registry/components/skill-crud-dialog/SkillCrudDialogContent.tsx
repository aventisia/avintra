import { RecordSheetLoading, RecordSheetUnavailable } from "@avplatform/ui/record-sheet";
import { type DialogCrudAction } from "@avplatform/ui/types";
import { PuzzlePieceIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";

import { SKILL_SCOPE_BASE_PATHS, TABLE_TAB_QUERY_PARAM } from "../../constants";
import { useSkillScope } from "../../contexts/skill-scope.context";
import { useFetchSkills } from "../../hooks/useFetchSkills.hook";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { useSkillFolderDialogStore } from "../../stores/skill-folder-dialog.store";
import { type SkillSource } from "../../types/skill-source.type";
import { SkillCrudForm } from "./SkillCrudForm";
import { SkillGitHubImportForm } from "./SkillGitHubImportForm";
import { SkillSourceSelector } from "./SkillSourceSelector";

interface SkillCrudDialogContentProps {
  crudAction: DialogCrudAction;
  rowId: string;
}

const SkillReadRedirect = ({ rowId }: { rowId: string }) => {
  const { data, isLoading } = useFetchSkills();
  const { isLibraryView } = useTableTab();
  const scope = useSkillScope();
  const name = data?.data.find((item) => item.id === rowId)?.name;
  if (isLoading) return <RecordSheetLoading label="Loading skill..." />;
  if (!name) return <RecordSheetUnavailable Icon={PuzzlePieceIcon} recordLabel="Skill" />;
  return (
    <Navigate
      replace
      to={`${SKILL_SCOPE_BASE_PATHS[scope]}/${rowId}?skill=${name}${
        isLibraryView ? `&${TABLE_TAB_QUERY_PARAM}=platform` : ""
      }`}
    />
  );
};

export const SkillCrudDialogContent = ({ crudAction, rowId }: SkillCrudDialogContentProps) => {
  const [source, setSource] = useState<SkillSource>("custom");
  const [initialFolderId] = useState(
    () => useSkillFolderDialogStore.getState().preselectedCreateFolderId,
  );
  const setPreselectedCreateFolderId = useSkillFolderDialogStore(
    (state) => state.setPreselectedCreateFolderId,
  );

  useEffect(() => {
    setPreselectedCreateFolderId(null);
  }, [setPreselectedCreateFolderId]);

  if (crudAction === "read") return <SkillReadRedirect rowId={rowId} />;
  if (crudAction === "update") {
    return <SkillCrudForm rowId={rowId} crudAction={crudAction} />;
  }
  return (
    <div className="flex flex-col gap-4">
      <SkillSourceSelector source={source} onSelect={setSource} />
      {source === "github" ? (
        <SkillGitHubImportForm initialFolderId={initialFolderId} />
      ) : (
        <SkillCrudForm rowId={rowId} crudAction={crudAction} initialFolderId={initialFolderId} />
      )}
    </div>
  );
};
