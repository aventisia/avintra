import { useShowAlertHandler } from "@avplatform/ui/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createElement, useMemo, useState } from "react";

import { ChatAutomationBar } from "../components/ChatAutomationBar.ee";
import { type ChatFileHandlers } from "../constants/chat-file.constant";
import { CHAT_FILES_QUERY_KEY, CHAT_FILE_QUERY_KEY } from "../constants/chat-query-keys.constant";
import { type ChatSessionHost } from "../types/chat-session-host.type";
import {
  SYNTHESIZED_FILE_TYPES,
  chatFileSize,
  findChatFile,
  readDataUrl,
  toDataUrl,
} from "../utils/chat-file.util";
import { useChatAutomation } from "./useChatAutomation.hook.ee";

const MAX_VERSION_BYTES = 10 * 1024 * 1024;

/**
 * Resolves each reply's file to the copy the server stored as a chat artifact, and
 * holds the open file's preview with its versions. Files are matched back by name,
 * type and size, so each reply opens its own version.
 */
export const useChatArtifacts = (
  host: ChatSessionHost,
  conversationId: string | undefined,
  previewId: string | null,
  setPreviewId: (id: string | null) => void,
  isEnabled = true,
) => {
  const queryClient = useQueryClient();
  const { showCustomAlertDialog } = useShowAlertHandler();
  const [isSavingVersion, setIsSavingVersion] = useState(false);
  const { data: storedFiles = [], isFetching } = useQuery({
    queryKey: [...CHAT_FILES_QUERY_KEY, conversationId],
    queryFn: () => host.artifacts.list(conversationId!),
    enabled: isEnabled && !!conversationId,
  });

  const stored = useMemo(
    () => storedFiles.filter((item) => item.origin !== "Uploaded"),
    [storedFiles],
  );

  const resolveFile: ChatFileHandlers["resolveFile"] = (file) => {
    const sizeBytes = chatFileSize(file.body);
    const candidates = stored.filter(
      (item) => item.name === file.name && item.contentType === file.contentType,
    );
    // The server builds binaries from specs, so their stored size never matches the spec text.
    if (SYNTHESIZED_FILE_TYPES.includes(file.contentType)) {
      const match = [...candidates].sort((a, b) => b.versionNumber - a.versionNumber)[0];
      if (match) return { id: match.id, sizeBytes: match.sizeBytes };
      return isFetching ? "saving" : null;
    }
    const match =
      candidates.find((item) => item.sizeBytes === sizeBytes) ??
      stored.find((item) => item.contentType === file.contentType && item.sizeBytes === sizeBytes);
    if (match) return { id: match.id };
    return isFetching ? "saving" : null;
  };

  const resolveStoredFile: NonNullable<ChatFileHandlers["resolveStoredFile"]> = (name) => {
    const match = stored
      .filter((item) => item.name === name)
      .sort((a, b) => b.versionNumber - a.versionNumber)[0];
    return match && { id: match.id, contentType: match.contentType, sizeBytes: match.sizeBytes };
  };

  const refreshStoredFiles = () =>
    void queryClient.invalidateQueries({ queryKey: CHAT_FILES_QUERY_KEY });

  const refreshAfterReply = (text: string) => {
    if (findChatFile(text)?.isComplete) refreshStoredFiles();
  };

  const preview = useQuery({
    queryKey: [...CHAT_FILE_QUERY_KEY, previewId],
    queryFn: () => host.artifacts.get(previewId!),
    enabled: isEnabled && !!previewId,
  });
  const current = preview.data;

  const previewFile = useMemo(
    () =>
      current && {
        name: current.name,
        contentType: current.contentType,
        sizeBytes: current.sizeBytes,
        url: current.blobPath.startsWith("data:") ? current.blobPath : null,
        slides: {
          artifactId: current.id,
          loadCount: host.artifacts.slideCount,
          loadSlide: host.artifacts.slide,
        },
      },
    [current, host.artifacts],
  );

  const versions = useMemo(
    () =>
      current
        ? stored
            .filter(
              (artifact) =>
                artifact.conversationId === current.conversationId &&
                artifact.name === current.name,
            )
            .map((artifact) => ({ id: artifact.id, versionNumber: artifact.versionNumber }))
        : [],
    [stored, current],
  );

  const automation = useChatAutomation(host, isEnabled && previewId ? current : undefined);

  const loadVersionText = async (id: string) => {
    const artifact = await queryClient.fetchQuery({
      queryKey: [...CHAT_FILE_QUERY_KEY, id],
      queryFn: () => host.artifacts.get(id),
    });
    return readDataUrl(artifact.blobPath);
  };

  const showError = (title: string, description: string) =>
    showCustomAlertDialog({
      isDestructive: false,
      title,
      description,
      confirmBtnText: "OK",
      confirmActionFn: () => {},
    });

  const saveVersion = async (body: string) => {
    if (!current || isSavingVersion) return;
    const sizeBytes = new Blob([body]).size;
    if (sizeBytes > MAX_VERSION_BYTES) {
      showError("File too large", "Each file must be 10 MB or smaller.");
      return;
    }
    setIsSavingVersion(true);
    try {
      const saved = await host.artifacts.create({
        conversationId: current.conversationId,
        name: current.name,
        contentType: current.contentType,
        sizeBytes,
        blobPath: toDataUrl(current.contentType, body),
        sourceArtifact: null,
        origin: "Generated",
      });
      await queryClient.invalidateQueries({ queryKey: CHAT_FILES_QUERY_KEY });
      setPreviewId(saved.id);
    } catch {
      showError("Version not saved", "The edited file could not be saved. Try again.");
    } finally {
      setIsSavingVersion(false);
    }
  };

  return {
    handlers: {
      resolveFile,
      onOpenFile: setPreviewId,
      resolveStoredFile,
      refreshStoredFiles,
    } satisfies ChatFileHandlers,
    refreshAfterReply,
    stored,
    panel:
      isEnabled && previewId
        ? {
            file: (automation.isShowingRun ? automation.runFile : previewFile) ?? null,
            versions: automation.isShowingRun ? [] : versions,
            activeVersionId: previewId,
            onSelectVersion: setPreviewId,
            onSaveVersion: automation.isShowingRun ? undefined : saveVersion,
            isSavingVersion,
            loadVersionText: automation.isShowingRun ? undefined : loadVersionText,
            isLoading: preview.isLoading || automation.isLoadingRunFile,
            onClose: () => setPreviewId(null),
            toolbar: automation.bar && createElement(ChatAutomationBar, automation.bar),
          }
        : null,
  };
};
