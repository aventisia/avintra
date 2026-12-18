import {
  FileCodeIcon,
  FileCsvIcon,
  FileDocIcon,
  FileImageIcon,
  FileMdIcon,
  FilePptIcon,
  FileTextIcon,
  FileXlsIcon,
  type Icon,
} from "@phosphor-icons/react";
import { createContext } from "react";

import type { ChatFile } from "../utils/chat-file.util";

export const NOT_PREVIEWABLE_FILE_MESSAGE =
  "This file can't be previewed here. Download it to open it.";

export const SLIDE_PREVIEW_UNAVAILABLE_MESSAGE =
  "Preview not available right now. Use Download to open the file.";

export const SLIDE_DESIGN_BLOCKED_MESSAGE =
  "The slide design can't be shown here, so this is its text. Use Download to open the file.";

/** Where a reply's file is: stored (with its id and, for binaries, its stored size), being saved, or not stored. */
export type ChatFileState = { id: string; sizeBytes?: number } | "saving" | null;

/** How the thread looks up and opens the files replies produce. */
export type ChatFileHandlers = {
  /** Called on each render of a reply's file, so keep it cheap. */
  resolveFile: (file: ChatFile) => ChatFileState;
  onOpenFile: (id: string) => void;
  /** Finds the stored file a code run saved, by its name; the newest version wins. */
  resolveStoredFile?: (
    name: string,
  ) => { id: string; contentType: string; sizeBytes: number } | null;
  /** Reloads the stored files, for a run whose files were saved after the list was read. */
  refreshStoredFiles?: () => void;
};

/** The thread's file handlers; null leaves files inline as code. */
export const ChatFileContext = createContext<ChatFileHandlers | null>(null);

/** The icon for each type a reply can store as a file, shared by chat cards and the Artifacts page. */
export const CHAT_FILE_ICONS: Record<string, Icon> = {
  "text/html": FileCodeIcon,
  "text/jsx": FileCodeIcon,
  "image/svg+xml": FileImageIcon,
  "text/csv": FileCsvIcon,
  "text/tab-separated-values": FileTextIcon,
  "text/markdown": FileMdIcon,
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": FileDocIcon,
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": FileXlsIcon,
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": FilePptIcon,
};
