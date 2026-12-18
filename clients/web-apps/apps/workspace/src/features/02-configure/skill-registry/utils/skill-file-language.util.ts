import { type SupportedLanguage } from "@avplatform/ui-editors";

import { getSkillFileExtension } from "./skill-file-path.util";

/**
 * Maps a skill file path to the syntax language used by the code editor.
 */
export const getSkillFileLanguage = (fileName: string): SupportedLanguage => {
  switch (getSkillFileExtension(fileName)) {
    case ".md":
    case ".markdown":
      return "markdown";
    case ".py":
      return "python";
    case ".js":
      return "javascript";
    case ".ts":
      return "typescript";
    case ".json":
      return "json";
    case ".yaml":
    case ".yml":
      return "yaml";
    case ".sh":
      return "shell";
    case ".ps1":
      return "powershell";
    default:
      return "text";
  }
};

/**
 * Checks whether a skill file renders a Markdown preview.
 */
export const isMarkdownSkillFile = (fileName: string): boolean => {
  const extension = getSkillFileExtension(fileName);
  return extension === ".md" || extension === ".markdown";
};
