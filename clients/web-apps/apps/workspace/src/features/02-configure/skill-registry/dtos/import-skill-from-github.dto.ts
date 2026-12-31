/**
 * Payload to import a skill from a public GitHub location.
 */
import type { ComponentTypeEnum } from "../enums/component-type.enum";

export interface ImportSkillFromGitHubDto {
  name: string;
  description?: string;
  folderId?: string | null;
  githubUrl: string;
  type?: ComponentTypeEnum;
  // omitted for space scope; backend defaults to false
  isGlobal?: boolean;
}
