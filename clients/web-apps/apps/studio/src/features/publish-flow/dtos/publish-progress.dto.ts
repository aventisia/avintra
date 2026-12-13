export interface PublishProgressDto {
  flowVersionId: string;
  phase: string;
  group?: string;
  state: "running" | "passed" | "failed";
  message?: string;
  groups?: string[];
  timestamp: string;
}
