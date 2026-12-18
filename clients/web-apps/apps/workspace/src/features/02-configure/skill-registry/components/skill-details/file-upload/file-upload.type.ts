export type FileUploadStatus = "queued" | "registering" | "completed" | "failed";

export type SkillUploadFile = {
  file: File;
  relativePath: string;
};

export type FileQueueItem = {
  id: string;
  file: File;
  relativePath: string;
  content: string;
  status: FileUploadStatus;
  stageMessage: string;
  errorMessage?: string;
};

export type WebkitEntry = {
  isFile: boolean;
  isDirectory: boolean;
  name: string;
  file?: (success: (file: File) => void, error?: (error: unknown) => void) => void;
  createReader?: () => {
    readEntries: (
      success: (entries: WebkitEntry[]) => void,
      error?: (error: unknown) => void,
    ) => void;
  };
};
