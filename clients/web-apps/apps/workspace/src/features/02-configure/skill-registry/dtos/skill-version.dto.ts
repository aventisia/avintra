export interface SkillVersionDto {
  id: string;
  skillId: string;
  versionNumber: number;
  changeSummary: string;
  isCurrent: boolean;
  createdBy?: string | null;
  createdOn?: string | Date | null;
}

export interface SkillVersionFileDto {
  fileName: string;
  content: string;
  fileType?: string | null;
  isRunnable: boolean;
  runnablePackages?: string | null;
  runnableTimeoutSeconds?: number | null;
}

export interface SkillVersionDetailDto extends SkillVersionDto {
  name: string;
  description?: string | null;
  files: SkillVersionFileDto[];
}
