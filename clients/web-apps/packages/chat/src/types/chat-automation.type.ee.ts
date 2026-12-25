/** A saved script that rebuilds a chat's files from freshly read data, as its owner sees it. */
export type ChatAutomation = {
  id: string;
  files: { name: string; outputName: string }[];
  sources: { label: string; reads: { tool: string; arguments: string }[] }[];
  latestRun: {
    ranAt: string;
    durationMs: number;
    stdout: string;
    files: { outputName: string; contentType: string; sizeBytes: number }[];
  } | null;
};

export type ChatAutomationRun = {
  status: "succeeded" | "failed";
  error: string | null;
  stdout: string;
  durationMs: number;
  automation: ChatAutomation | null;
};

export type ChatAutomationRunFile = {
  name: string;
  contentType: string;
  sizeBytes: number;
  blobPath: string;
};
