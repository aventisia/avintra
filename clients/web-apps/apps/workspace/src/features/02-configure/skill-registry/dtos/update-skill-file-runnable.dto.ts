export interface UpdateSkillFileRunnableDto {
  isRunnable: boolean;
  runnablePackages?: string | null;
  runnableTimeoutSeconds?: number | null;
}
