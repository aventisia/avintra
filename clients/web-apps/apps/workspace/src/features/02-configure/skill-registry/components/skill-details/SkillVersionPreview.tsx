import { EmptyState } from "@avplatform/ui";
import { LockedActionTooltip } from "@avplatform/ui/action-lock";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
import { useShowAlertHandler } from "@avplatform/ui/hooks";
import { useEffect, useState } from "react";

import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/react-toolkit/ui/resizable";

import { SkillVersionDto, SkillVersionFileDto } from "../../dtos/skill-version.dto";
import { useFetchSkillVersion } from "../../hooks/useFetchSkillVersion.hook";
import { useMakeSkillVersionCurrent } from "../../hooks/useMakeSkillVersionCurrent.hook";
import { getDefaultSkillFilePath } from "../../utils/skill-file-tree.util";
import { SkillFileTree } from "./SkillFileTree";
import { SkillVersionFilePane } from "./SkillVersionFilePane";

const EMPTY_FILES: SkillVersionFileDto[] = [];

type SkillVersionPreviewProps = {
  skillId: string;
  versionId: string;
  versions: SkillVersionDto[];
  canManageFiles: boolean;
  locked: boolean;
};

/**
 * Read-only preview of one skill version with its captured metadata and files.
 */
export const SkillVersionPreview = ({
  skillId,
  versionId,
  versions,
  canManageFiles,
  locked,
}: SkillVersionPreviewProps) => {
  const { showCustomAlertDialog } = useShowAlertHandler();
  const { data: versionResponse, isLoading, isError } = useFetchSkillVersion(skillId, versionId);
  const makeCurrentMutation = useMakeSkillVersionCurrent(skillId);
  const [selectedPath, setSelectedPath] = useState<string | null>(null);

  const detail = versionResponse?.data;
  const files = detail?.files ?? EMPTY_FILES;

  useEffect(() => {
    if (!detail) return;
    setSelectedPath((current) => {
      if (
        current &&
        detail.files.some((file) => file.fileName.toLowerCase() === current.toLowerCase())
      ) {
        return current;
      }
      return getDefaultSkillFilePath(detail.files);
    });
  }, [detail]);

  if (isLoading) {
    return (
      <div className="grid h-full place-items-center p-6 text-sm text-muted-foreground">
        Loading version...
      </div>
    );
  }

  if (isError || !detail) {
    return (
      <div className="grid h-full place-items-center p-6">
        <EmptyState
          primaryMessage="Version could not be loaded"
          secondaryMessage="Select another version or try again."
        />
      </div>
    );
  }

  const currentVersion = versions.find((version) => version.isCurrent);
  const isNewerThanCurrent = currentVersion
    ? detail.versionNumber > currentVersion.versionNumber
    : false;
  const selectedFile =
    files.find((file) => file.fileName.toLowerCase() === selectedPath?.toLowerCase()) ?? null;

  const handleRevert = () => {
    showCustomAlertDialog({
      isDestructive: false,
      title: isNewerThanCurrent
        ? `Make version ${detail.versionNumber} the current version?`
        : `Revert to version ${detail.versionNumber}?`,
      description: `The live skill "${detail.name}" and all of its files will match this version. No versions are deleted or duplicated.`,
      confirmBtnText: isNewerThanCurrent ? "Yes, make current" : "Yes, revert",
      showLoadingOnConfirm: true,
      confirmActionFn: async () => {
        try {
          await makeCurrentMutation.mutateAsync(detail.id);
        } catch {
          // The mutation hook shows the backend error.
        }
      },
    });
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      {!detail.isCurrent && (
        <div
          role="status"
          className="flex flex-wrap items-start justify-between gap-3 border-b border-warn/30 bg-warn/10 px-4 py-3"
        >
          <div className="min-w-0">
            <p className="text-sm font-medium text-ink">This is not the current version</p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              You are viewing version {detail.versionNumber} read-only. The live skill may differ.
            </p>
          </div>
          {canManageFiles && (
            <LockedActionTooltip>
              <Button
                size="sm"
                disabled={locked || makeCurrentMutation.isPending}
                onClick={handleRevert}
              >
                {isNewerThanCurrent ? "Make this the current version" : "Revert to this version"}
              </Button>
            </LockedActionTooltip>
          )}
        </div>
      )}
      <div className="border-b border-line px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="min-w-0 truncate text-base font-semibold tracking-tight text-ink">
            {detail.name}
          </h2>
          <Badge variant="secondary">Version {detail.versionNumber}</Badge>
          {detail.isCurrent && <Badge variant="completed">Current</Badge>}
        </div>
        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
          {detail.description?.trim() || "No description."}
        </p>
      </div>
      <div className="min-h-0 flex-1">
        <ResizablePanelGroup orientation="horizontal" className="min-h-0 flex-1">
          <ResizablePanel
            id="skill-version-tree"
            defaultSize="24%"
            minSize="16%"
            maxSize="40%"
            className="flex min-h-0 flex-col"
          >
            <div className="border-b border-line px-3 py-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Files
            </div>
            <div className="min-h-0 flex-1 overflow-hidden">
              <SkillFileTree
                files={files}
                selectedPath={selectedPath}
                onSelectFile={setSelectedPath}
              />
            </div>
          </ResizablePanel>
          <ResizableHandle />
          <ResizablePanel id="skill-version-file" minSize="50%" className="min-h-0 min-w-0">
            {selectedFile ? (
              <SkillVersionFilePane key={selectedFile.fileName} file={selectedFile} />
            ) : (
              <div className="grid h-full place-items-center p-6">
                <EmptyState
                  primaryMessage="No files in this version"
                  secondaryMessage="This version snapshot has no files."
                />
              </div>
            )}
          </ResizablePanel>
        </ResizablePanelGroup>
      </div>
    </div>
  );
};
