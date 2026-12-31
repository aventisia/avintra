/**
 * Represents a folder that groups skills, either platform-wide or within the current tenant.
 */
export interface SkillFolderDto {
  id: string;
  isGlobal: boolean;
  name: string;
  description?: string | null;
  color?: string | null;
  /** Number of skills assigned to the folder when the caller can manage it; otherwise 0. */
  skillCount: number;
}
