import { EmptyState } from "@avplatform/ui";
import { useActionLock } from "@avplatform/ui/action-lock";
import { useShowAlertHandler } from "@avplatform/ui/hooks";
import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";

import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/react-toolkit/ui/resizable";

import { SkillFileDto } from "../../dtos/skill-file.dto";
import { useFetchSkillById } from "../../hooks/useFetchSkillById.hook";
import { useFetchSkillFiles } from "../../hooks/useFetchSkillFiles.hook";
import { useRenameSkillFile } from "../../hooks/useRenameSkillFile.hook";
import { useRenameSkillFolder } from "../../hooks/useRenameSkillFolder.hook";
import { useSkillManagement } from "../../hooks/useSkillManagement.hook";
import { useSkillUnsavedChangesGuard } from "../../hooks/useSkillUnsavedChangesGuard.hook";
import { buildRenamedSkillFilePath, isSkillFileInFolder } from "../../utils/skill-file-path.util";
import {
  getDefaultSkillFilePath,
  getNeighborSkillFilePath,
} from "../../utils/skill-file-tree.util";
import { SkillDetailsHeader } from "./SkillDetailsHeader";
import { SkillFilePane } from "./SkillFilePane";
import { SkillFileTree } from "./SkillFileTree";
import { SkillFileUploadDialog } from "./SkillFileUploadDialog";
import { SkillVersionHistory } from "./SkillVersionHistory";

const EMPTY_FILES: SkillFileDto[] = [];

/**
 * Skill details workspace with Contents tree/editor and Version history views.
 */
export const SkillDetailsWorkspace = () => {
  const { id: skillId = "" } = useParams();
  const [searchParams] = useSearchParams();
  const querySkillName = searchParams.get("skill") ?? "Skill not found";
  const { locked } = useActionLock();
  const { showDefaultAlertDialog } = useShowAlertHandler();

  const { data: skillResponse } = useFetchSkillById(skillId);
  const { data: filesResponse, isFetching: isFilesFetching } = useFetchSkillFiles(skillId);
  const skill = skillResponse?.data;
  const liveSkillName = skill?.name?.trim() || querySkillName;
  const filesResponseData = filesResponse?.data;
  const files = filesResponseData ?? EMPTY_FILES;
  const { canManageFiles, isGlobalLibrary } = useSkillManagement(skill);

  const [activeView, setActiveView] = useState<"contents" | "versions">("contents");
  const [selectedFilePath, setSelectedFilePath] = useState<string | null>(null);
  const [dirtyPath, setDirtyPath] = useState<string | null>(null);
  const isDirty = dirtyPath !== null;

  const lastFilesWithSelectionRef = useRef<SkillFileDto[]>(files);

  useEffect(() => {
    if (!filesResponseData) return;
    setSelectedFilePath((current) => {
      if (
        current &&
        filesResponseData.some((file) => file.fileName.toLowerCase() === current.toLowerCase())
      ) {
        return current;
      }
      return getDefaultSkillFilePath(filesResponseData);
    });
  }, [filesResponseData]);

  useEffect(() => {
    if (
      selectedFilePath &&
      files.some((file) => file.fileName.toLowerCase() === selectedFilePath.toLowerCase())
    ) {
      lastFilesWithSelectionRef.current = files;
    }
  }, [files, selectedFilePath]);

  const handleDirtyChange = useCallback(
    (dirty: boolean) => {
      setDirtyPath(dirty ? selectedFilePath : null);
    },
    [selectedFilePath],
  );

  const discardDirtyChanges = useCallback(() => {
    setDirtyPath(null);
  }, []);

  const { allowLeave } = useSkillUnsavedChangesGuard(isDirty, discardDirtyChanges);

  const confirmDiscard = useCallback(
    (action: () => void) => {
      if (!isDirty) {
        action();
        return;
      }
      showDefaultAlertDialog({
        alertType: "unsaved",
        confirmActionFn: () => {
          discardDirtyChanges();
          action();
        },
      });
    },
    [discardDirtyChanges, isDirty, showDefaultAlertDialog],
  );

  const handleSelectFile = (fileName: string) => {
    if (fileName.toLowerCase() === selectedFilePath?.toLowerCase()) return;
    confirmDiscard(() => setSelectedFilePath(fileName));
  };

  const handleFileDeleted = (fileName: string) => {
    const neighbor = getNeighborSkillFilePath(lastFilesWithSelectionRef.current, fileName);
    setDirtyPath(null);
    setSelectedFilePath(neighbor);
  };

  const handleViewChange = (view: "contents" | "versions") => {
    if (view === activeView) return;
    confirmDiscard(() => setActiveView(view));
  };

  const handleFileRenamed = useCallback((oldFileName: string, newFileName: string) => {
    setSelectedFilePath((current) =>
      current?.toLowerCase() === oldFileName.toLowerCase() ? newFileName : current,
    );
  }, []);

  const handleFolderRenamed = useCallback((oldFolderPath: string, newFolderPath: string) => {
    setSelectedFilePath((current) =>
      current && isSkillFileInFolder(current, oldFolderPath)
        ? buildRenamedSkillFilePath(current, oldFolderPath, newFolderPath)
        : current,
    );
  }, []);

  const renameFileMutation = useRenameSkillFile(skillId, handleFileRenamed);
  const renameFolderMutation = useRenameSkillFolder(skillId, handleFolderRenamed);

  const handleRenameFile = async (oldFileName: string, newFileName: string) => {
    const file = files.find(
      (candidate) => candidate.fileName.toLowerCase() === oldFileName.toLowerCase(),
    );
    if (!file) throw new Error("Skill file not found");
    await renameFileMutation.mutateAsync({ fileId: file.id, oldFileName, fileName: newFileName });
  };

  const handleRenameFolder = async (oldFolderPath: string, newFolderPath: string) => {
    await renameFolderMutation.mutateAsync({
      folderPath: oldFolderPath,
      newFolderPath,
    });
  };

  const handleFilesAdded = (addedFileName?: string) => {
    if (!addedFileName) return;
    confirmDiscard(() => {
      setActiveView("contents");
      setSelectedFilePath(addedFileName);
    });
  };

  const selectedFile =
    files.find((file) => file.fileName.toLowerCase() === selectedFilePath?.toLowerCase()) ?? null;
  const isWaitingForSelectedFile = Boolean(selectedFilePath) && !selectedFile && isFilesFetching;

  return (
    <div className="flex h-[calc(100vh-3.5rem)] flex-col gap-3 pb-4 pt-[17px]">
      <SkillDetailsHeader
        skillId={skillId}
        skillName={querySkillName}
        activeView={activeView}
        onViewChange={handleViewChange}
        allowLeave={allowLeave}
      />

      <div className="min-h-0 flex-1">
        {activeView === "contents" ? (
          <ResizablePanelGroup
            orientation="horizontal"
            className="min-h-0 flex-1 overflow-hidden rounded-lg border border-line bg-surface"
          >
            <ResizablePanel
              id="skill-file-tree"
              defaultSize="23%"
              minSize="16%"
              maxSize="40%"
              className="flex min-h-0 flex-col"
            >
              <div className="flex items-center justify-between border-b border-line px-3 py-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  Contents
                </span>
                <span className="rounded-sm bg-sunken px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                  {files.length}
                </span>
              </div>
              <div className="min-h-0 flex-1 overflow-hidden">
                {files.length > 0 ? (
                  <SkillFileTree
                    files={files}
                    selectedPath={selectedFilePath}
                    dirtyPath={dirtyPath}
                    canManageFiles={canManageFiles}
                    onSelectFile={handleSelectFile}
                    onRenameFile={handleRenameFile}
                    onRenameFolder={handleRenameFolder}
                  />
                ) : (
                  <div className="p-3 text-xs text-muted-foreground">No files yet.</div>
                )}
              </div>
            </ResizablePanel>
            <ResizableHandle />
            <ResizablePanel id="skill-file-pane" minSize="50%" className="min-h-0 min-w-0">
              {selectedFile ? (
                <SkillFilePane
                  key={selectedFile.id}
                  skillId={skillId}
                  file={selectedFile}
                  canManageFiles={canManageFiles}
                  locked={locked}
                  isGlobalLibrary={isGlobalLibrary}
                  onDirtyChange={handleDirtyChange}
                  onDeleted={handleFileDeleted}
                />
              ) : isWaitingForSelectedFile ? (
                <div className="grid h-full place-items-center p-6 text-sm text-muted-foreground">
                  Loading file...
                </div>
              ) : (
                <div className="grid h-full place-items-center p-6">
                  <EmptyState
                    primaryMessage={files.length === 0 ? "No files yet" : "Select a file"}
                    secondaryMessage={
                      files.length === 0
                        ? canManageFiles
                          ? "Add a SKILL.md or supporting files to get started."
                          : "This skill has no files."
                        : "Choose a file from the Contents tree to view or edit it."
                    }
                  />
                </div>
              )}
            </ResizablePanel>
          </ResizablePanelGroup>
        ) : (
          <SkillVersionHistory skillId={skillId} canManageFiles={canManageFiles} locked={locked} />
        )}
      </div>

      <SkillFileUploadDialog
        skillId={skillId}
        skillName={liveSkillName}
        existingFileNames={files.map((file) => file.fileName)}
        onAdded={handleFilesAdded}
      />
    </div>
  );
};
