import { useAuiState } from "@assistant-ui/react";
import { useContext, useEffect, useRef } from "react";

import { ChatFileContext } from "../constants/chat-file.constant";
import {
  SAVE_AUTOMATION_TOOL_NAME,
  isSandboxToolName,
  readSandboxFileNames,
} from "../utils/sandbox-run.util";
import { ChatFileCard } from "./ChatFileCard";

/** The files code runs in this reply saved to the chat, as cards that open them. */
export const ChatSandboxFiles = () => {
  const files = useContext(ChatFileContext);
  const namesKey = useAuiState((s) =>
    s.message.content
      .flatMap((part) =>
        part.type === "tool-call" && isSandboxToolName(part.toolName)
          ? readSandboxFileNames(part.result)
          : [],
      )
      .join("\n"),
  );
  // IMPORTANT NOTE: a live approval resume never puts the result on the approved call, so an
  // approved save counts once the reply stops running.
  const saves = useAuiState(
    (s) =>
      s.message.content.filter(
        (part) =>
          part.type === "tool-call" &&
          part.toolName === SAVE_AUTOMATION_TOOL_NAME &&
          (part.result !== undefined ||
            (part.approval?.approved === true && s.message.status?.type !== "running")),
      ).length,
  );
  const names = namesKey ? [...new Set(namesKey.split("\n"))] : [];
  const filesRef = useRef(files);
  filesRef.current = files;

  useEffect(() => {
    const handlers = filesRef.current;
    if (namesKey && namesKey.split("\n").some((name) => !handlers?.resolveStoredFile?.(name)))
      handlers?.refreshStoredFiles?.();
  }, [namesKey]);

  useEffect(() => {
    if (saves) filesRef.current?.refreshStoredFiles?.();
  }, [saves]);

  if (!files?.resolveStoredFile) return null;
  return (
    <>
      {names.map((name) => {
        const stored = files.resolveStoredFile!(name);
        return stored ? (
          <ChatFileCard
            key={name}
            name={name}
            contentType={stored.contentType}
            sizeBytes={stored.sizeBytes}
            onOpen={() => files.onOpenFile(stored.id)}
          />
        ) : (
          <ChatFileCard key={name} name={name} contentType="" progress="Saving…" />
        );
      })}
    </>
  );
};
