export interface SkillFileDto {
  id: string;
  fileName: string;
  fileSize: string;
  contentType?: string;
  fileType: string;
  isRunnable: boolean;
  runnablePackages?: string | null;
  runnableTimeoutSeconds?: number | null;
  content?: string;
  createdBy: string;
  createdOn: Date | string;
}
