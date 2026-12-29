import { LockedActionTooltip, useActionLock } from "@avplatform/ui/action-lock";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { DownloadSimpleIcon, PlusIcon } from "@phosphor-icons/react";

import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

import { downloadSkillZip } from "../../apis/skill-registry-file.apis";
import { SkillTableDto } from "../../dtos/skill-table.dto";
import { ComponentTypeEnum } from "../../enums/component-type.enum";
import { useFetchSkillById } from "../../hooks/useFetchSkillById.hook";
import { useSkillManagement } from "../../hooks/useSkillManagement.hook";
import { useSkillFilesDialogStore } from "../../stores/skill-files-upload-dialog.store";
import { TableHeading } from "./TableHeading";

const statusOf = (skill?: SkillTableDto) => {
  if (!skill) return "Active";
  if (skill.isDisabled) return "Disabled";
  if (skill.isActive === false) return skill.isTenantDisabled ? "Disabled for tenant" : "Disabled";
  return "Active";
};

const formatAccessLevel = (accessLevel?: ResourceAccessTypeEnum) =>
  accessLevel?.replace(/([A-Z])/g, " $1") ?? "Personal";

/**
 * Header for the skill details page with live metadata, badges and primary actions.
 */
export const SkillDetailsHeader = ({
  skillId,
  skillName,
  activeView,
  onViewChange,
}: {
  skillId: string;
  skillName: string;
  activeView: "contents" | "versions";
  onViewChange: (view: "contents" | "versions") => void;
}) => {
  const { locked } = useActionLock();
  const { data: skillResponse } = useFetchSkillById(skillId);
  const skill = skillResponse?.data;
  const liveSkillName = skill?.name?.trim() || skillName;
  const { canManageFiles, isGlobalLibrary } = useSkillManagement(skill);
  const { setShowDialog } = useSkillFilesDialogStore();

  const handleDownload = () => {
    downloadSkillZip(skillId)
      .then((blob) => {
        const url = window.URL.createObjectURL(blob as Blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `${liveSkillName}.zip`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        window.URL.revokeObjectURL(url);
      })
      .catch((error) => toast.error(getMutationErrorMessage(error)));
  };

  const status = statusOf(skill);
  const statusVariant =
    status === "Active" ? "completed" : status === "Disabled" ? "failed" : "secondary";
  const description = skill?.description?.trim() || "No description yet.";

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <TableHeading skillName={liveSkillName} />
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
          <Button size="sm" variant="outline" onClick={handleDownload}>
            <DownloadSimpleIcon className="mr-1 size-3.5" />
            Download
          </Button>
          {canManageFiles && (
            <LockedActionTooltip>
              <Button
                size="sm"
                variant="outline"
                disabled={locked}
                onClick={() => setShowDialog(true)}
              >
                <PlusIcon className="mr-1 size-3.5" />
                Add file
              </Button>
            </LockedActionTooltip>
          )}
        </div>
      </div>
      <div className="min-w-0">
        <div className="ml-1 flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold tracking-tight text-ink">{liveSkillName}</h1>
          <Badge variant={statusVariant}>{status}</Badge>
          <Badge variant="outline">
            {isGlobalLibrary
              ? "Global library"
              : skill?.type === ComponentTypeEnum.Platform
                ? "Tenant library"
                : "Custom skill"}
          </Badge>
          {skill && <Badge variant="secondary">{formatAccessLevel(skill.accessLevel)}</Badge>}
          {skill?.isTenantWideAccess && <Badge variant="secondary">Tenant-wide</Badge>}
        </div>
        <p
          className="ml-1 mt-1 line-clamp-2 w-full text-[13px] leading-5 text-muted-foreground"
          title={description}
        >
          {description}
        </p>
      </div>

      <div className="flex items-center gap-5 border-b border-line">
        <button
          type="button"
          className={`relative h-9 px-0.5 text-body-sm font-semibold transition-colors ${
            activeView === "contents"
              ? "text-ink after:absolute after:inset-x-0 after:-bottom-px after:h-0.5 after:rounded-t-[2px] after:bg-indicator"
              : "text-muted-foreground hover:text-ink"
          }`}
          onClick={() => onViewChange("contents")}
        >
          Contents
        </button>
        <button
          type="button"
          className={`relative h-9 px-0.5 text-body-sm font-semibold transition-colors ${
            activeView === "versions"
              ? "text-ink after:absolute after:inset-x-0 after:-bottom-px after:h-0.5 after:rounded-t-[2px] after:bg-indicator"
              : "text-muted-foreground hover:text-ink"
          }`}
          onClick={() => onViewChange("versions")}
        >
          Version history
        </button>
      </div>
    </div>
  );
};
