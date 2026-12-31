/**
 * Payload to update a skill folder's name, description and color.
 */
export interface UpdateSkillFolderDto {
  id: string;
  name: string;
  description?: string;
  color?: string;
}
