import {
  CheckCircleIcon,
  CircleNotchIcon,
  FileTextIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";

import type { FileUploadStatus } from "./file-upload.type";

/**
 * Formats a byte count into a human-readable string.
 */
export const formatFileSize = (bytes: number): string => {
  if (bytes === 0) return "0 Bytes";
  const k = 1024;
  const sizes = ["Bytes", "KB", "MB"];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return Math.round((bytes / Math.pow(k, i)) * 100) / 100 + " " + sizes[i];
};

/**
 * Reads a file as plain text.
 */
export const fileToText = (file: File): Promise<string> => {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = reject;
    reader.readAsText(file);
  });
};

/**
 * Maps selected or dropped files to queue entries that preserve relative folder paths.
 */
export const toSkillUploadFiles = (files: File[]): { file: File; relativePath: string }[] =>
  files.map((file) => ({
    file,
    relativePath: (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name,
  }));

const STATUS_COLORS: Record<FileUploadStatus, string> = {
  completed: "text-ok",
  failed: "text-bad",
  registering: "text-primary",
  queued: "text-muted-foreground",
};

export const getStatusColor = (status: FileUploadStatus): string =>
  STATUS_COLORS[status] ?? "text-muted-foreground";

const STATUS_ICONS: Record<FileUploadStatus, React.ReactNode> = {
  completed: <CheckCircleIcon className="h-4 w-4 text-ok" />,
  failed: <WarningCircleIcon className="h-4 w-4 text-bad" />,
  registering: <CircleNotchIcon className="h-4 w-4 animate-spin text-live" />,
  queued: <FileTextIcon className="h-4 w-4 text-muted-foreground" />,
};

export const getStatusIcon = (status: FileUploadStatus): React.ReactNode =>
  STATUS_ICONS[status] ?? <FileTextIcon className="h-4 w-4 text-muted-foreground" />;
