/**
 * Payload to import a skill from a public GitHub location.
 */
export interface ImportSkillFromGitHubDto {
  name: string;
  description?: string;
  githubUrl: string;
}
