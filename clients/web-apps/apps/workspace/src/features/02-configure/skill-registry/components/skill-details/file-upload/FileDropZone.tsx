import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import { CloudArrowUpIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";

import type { SkillUploadFile, WebkitEntry } from "./file-upload.type";
import { toSkillUploadFiles } from "./file-upload.util";

type FileDropZoneProps = {
  onDropFiles: (files: SkillUploadFile[]) => void;
  isDisabled?: boolean;
};

type DirectoryReader = NonNullable<WebkitEntry["createReader"]> extends () => infer R ? R : never;

const getWebkitEntry = (item: DataTransferItem): WebkitEntry | null => {
  const webkitItem = item as DataTransferItem & {
    webkitGetAsEntry?: () => WebkitEntry | null;
  };
  return webkitItem.webkitGetAsEntry?.() ?? null;
};

const readFileEntry = (entry: WebkitEntry): Promise<File> =>
  new Promise((resolve, reject) => {
    entry.file?.(resolve, reject);
  });

const readAllEntries = async (reader: DirectoryReader): Promise<WebkitEntry[]> => {
  const all: WebkitEntry[] = [];
  // IMPORTANT NOTE: Chromium returns directory entries in batches and only signals completion with an empty batch.
  while (true) {
    const batch = await new Promise<WebkitEntry[]>((resolve, reject) =>
      reader.readEntries(resolve, reject),
    );
    if (batch.length === 0) return all;
    all.push(...batch);
  }
};

const traverseEntry = async (
  entry: WebkitEntry,
  parentPath: string,
): Promise<SkillUploadFile[]> => {
  const nextPath = parentPath ? `${parentPath}/${entry.name}` : entry.name;
  if (entry.isFile) {
    const file = await readFileEntry(entry);
    return [{ file, relativePath: nextPath }];
  }
  if (entry.isDirectory && entry.createReader) {
    const reader = entry.createReader();
    const children = await readAllEntries(reader);
    const nested = await Promise.all(children.map((child) => traverseEntry(child, nextPath)));
    return nested.flat();
  }
  return [];
};

/**
 * Drag-and-drop and picker zone for uploading files or whole folders with relative paths.
 */
export const FileDropZone = ({ onDropFiles, isDisabled = false }: FileDropZoneProps) => {
  const [isDragActive, setIsDragActive] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const folderInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    folderInputRef.current?.setAttribute("webkitdirectory", "");
    folderInputRef.current?.setAttribute("directory", "");
  }, []);

  const handleDrop = async (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragActive(false);
    if (isDisabled) return;

    const entries: WebkitEntry[] = [];
    for (const item of Array.from(event.dataTransfer.items ?? [])) {
      const entry = getWebkitEntry(item);
      if (entry) entries.push(entry);
    }

    if (entries.length > 0) {
      const collected = await Promise.all(entries.map((entry) => traverseEntry(entry, "")));
      onDropFiles(collected.flat());
      return;
    }

    onDropFiles(toSkillUploadFiles(Array.from(event.dataTransfer.files ?? [])));
  };

  const handleInputChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? []);
    if (files.length > 0) onDropFiles(toSkillUploadFiles(files));
    event.target.value = "";
  };

  return (
    <div
      className={cn(
        "flex h-[11rem] flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-4 transition-colors",
        isDragActive
          ? "border-primary bg-primary/5"
          : "border-line-strong hover:border-primary hover:bg-primary/5",
        isDisabled && "pointer-events-none opacity-60",
      )}
      onDragOver={(event) => {
        event.preventDefault();
        setIsDragActive(true);
      }}
      onDragLeave={() => setIsDragActive(false)}
      onDrop={handleDrop}
    >
      <input
        ref={fileInputRef}
        type="file"
        multiple
        className="hidden"
        onChange={handleInputChange}
      />
      <input
        ref={folderInputRef}
        type="file"
        multiple
        className="hidden"
        onChange={handleInputChange}
      />
      {isDragActive ? (
        <span className="text-sm text-primary">Drop files or folders here...</span>
      ) : (
        <>
          <CloudArrowUpIcon className="size-8 text-muted-foreground opacity-50" />
          <span className="text-sm font-medium text-ink-2">
            Drag &amp; drop files or folders here
          </span>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="link"
              size="sm"
              onClick={() => fileInputRef.current?.click()}
            >
              Choose files
            </Button>
            <span className="text-xs text-muted-foreground">or</span>
            <Button
              type="button"
              variant="link"
              size="sm"
              onClick={() => folderInputRef.current?.click()}
            >
              Upload folder
            </Button>
          </div>
          <span className="text-2xs text-muted-foreground">
            Markdown, Python, JavaScript/TypeScript, JSON, YAML, Shell, PowerShell, CSV, TXT
          </span>
        </>
      )}
    </div>
  );
};
