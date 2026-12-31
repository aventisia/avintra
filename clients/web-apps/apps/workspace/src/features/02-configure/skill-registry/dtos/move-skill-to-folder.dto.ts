/**
 * Payload to move a skill into a folder or back to the unfiled list.
 */
export interface MoveSkillToFolderDto {
  skillId: string;
  folderId: string | null;
}
