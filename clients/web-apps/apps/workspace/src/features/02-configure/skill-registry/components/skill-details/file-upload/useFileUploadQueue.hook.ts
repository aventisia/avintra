import { useCallback, useMemo, useState } from "react";

import {
  validateSkillFileContent,
  validateSkillFilePath,
} from "../../../utils/skill-file-path.util";
import type { FileQueueItem, SkillUploadFile } from "./file-upload.type";
import { fileToText } from "./file-upload.util";

const MAX_SKILL_FILES = 100;
const MAX_FILE_BYTES = 1024 * 1024;
const MAX_TOTAL_BYTES = 5 * 1024 * 1024;

type UseFileUploadQueueOptions = {
  existingPaths: string[];
  existingFileCount: number;
};

/**
 * Manages the skill file upload queue and validates paths, duplicates, emptiness and size.
 */
export const useFileUploadQueue = ({
  existingPaths,
  existingFileCount,
}: UseFileUploadQueueOptions) => {
  const [fileQueue, setFileQueue] = useState<FileQueueItem[]>([]);
  const [activeFileId, setActiveFileId] = useState<string | null>(null);

  const updateFileStatus = useCallback(
    (
      id: string,
      update: Partial<Pick<FileQueueItem, "status" | "stageMessage" | "errorMessage">>,
    ) => {
      setFileQueue((prev) => prev.map((f) => (f.id === id ? { ...f, ...update } : f)));
    },
    [],
  );

  const onDropFiles = useCallback(
    async (incoming: SkillUploadFile[]) => {
      const prepared = await Promise.all(
        incoming.map(async (item) => {
          const id = crypto.randomUUID();
          let content = "";
          let readError: string | null = null;
          if (item.file.size <= MAX_FILE_BYTES) {
            try {
              content = await fileToText(item.file);
            } catch {
              readError = "Could not read this file as text.";
            }
          }
          return { id, item, content, readError };
        }),
      );

      setFileQueue((prev) => {
        const plannedPaths = [
          ...existingPaths,
          ...prev.filter((item) => item.status !== "failed").map((item) => item.relativePath),
        ];
        let acceptedCount =
          existingFileCount + prev.filter((item) => item.status !== "failed").length;
        let queuedBytes = prev
          .filter((item) => item.status !== "failed")
          .reduce((total, item) => total + new TextEncoder().encode(item.content).length, 0);

        const newItems: FileQueueItem[] = [];
        for (const entry of prepared) {
          const { id, item, content, readError } = entry;
          let errorMessage: string | null = null;
          const trimmedPath = item.relativePath.trim();

          errorMessage = validateSkillFilePath(trimmedPath, plannedPaths);

          if (!errorMessage && item.file.size > MAX_FILE_BYTES) {
            errorMessage = "File is too large (max 1 MB per file).";
          }

          if (!errorMessage && readError) {
            errorMessage = readError;
          }

          if (!errorMessage && content.trim().length === 0) {
            errorMessage = "File is empty.";
          }

          if (!errorMessage) {
            errorMessage = validateSkillFileContent(content);
          }

          if (!errorMessage && acceptedCount >= MAX_SKILL_FILES) {
            errorMessage = `A skill can have at most ${MAX_SKILL_FILES} files.`;
          }

          if (!errorMessage) {
            queuedBytes += new TextEncoder().encode(content).length;
            if (queuedBytes > MAX_TOTAL_BYTES) {
              errorMessage = "Selected files are too large (max 5 MB total).";
            }
          }

          if (!errorMessage) {
            plannedPaths.push(trimmedPath);
            acceptedCount += 1;
          }

          newItems.push({
            id,
            file: item.file,
            relativePath: trimmedPath || item.relativePath,
            content,
            status: errorMessage ? "failed" : "queued",
            stageMessage: errorMessage ? "Invalid file" : "Queued",
            errorMessage: errorMessage ?? undefined,
          });
        }

        return [...prev, ...newItems];
      });
    },
    [existingPaths, existingFileCount],
  );

  const handleRemoveFile = useCallback((id: string) => {
    setFileQueue((prev) => prev.filter((f) => f.id !== id));
  }, []);

  const setActive = useCallback(
    (id: string | null) => {
      setActiveFileId(id);
      if (id) {
        updateFileStatus(id, { status: "registering", stageMessage: "Registering file..." });
      }
    },
    [updateFileStatus],
  );

  const markCompleted = useCallback(
    (id: string) => {
      updateFileStatus(id, { status: "completed", stageMessage: "Upload complete" });
    },
    [updateFileStatus],
  );

  const markFailed = useCallback(
    (id: string, errorMessage?: string) => {
      updateFileStatus(id, {
        status: "failed",
        stageMessage: "Upload failed",
        errorMessage,
      });
    },
    [updateFileStatus],
  );

  const completedCount = fileQueue.filter((f) => f.status === "completed").length;
  const queuedCount = fileQueue.filter((f) => f.status === "queued").length;
  const totalCount = fileQueue.length;
  const activeFile = activeFileId ? fileQueue.find((f) => f.id === activeFileId) : null;
  const isPending = fileQueue.some((f) => f.status === "registering");
  const hasInvalidFiles = useMemo(
    () => fileQueue.some((f) => f.status === "failed" && f.stageMessage === "Invalid file"),
    [fileQueue],
  );

  return {
    fileQueue,
    activeFileId,
    activeFile,
    isPending,
    completedCount,
    queuedCount,
    totalCount,
    hasInvalidFiles,
    onDropFiles,
    handleRemoveFile,
    setActive,
    markCompleted,
    markFailed,
    updateFileStatus,
  };
};
