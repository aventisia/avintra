export interface SkillFileDto {
  id: string;
  skillId?: string;
  fileName: string;
  content?: string | null;
  fileType?: string | null;
  isRunnable: boolean;
  runnablePackages?: string | null;
  runnableTimeoutSeconds?: number | null;
  createdBy?: string | null;
  createdOn?: string | Date | null;
}
