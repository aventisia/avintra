export const SUPPORTED_SKILL_FILE_EXTENSIONS = [
  ".md",
  ".markdown",
  ".py",
  ".js",
  ".ts",
  ".json",
  ".yaml",
  ".yml",
  ".sh",
  ".ps1",
  ".csv",
  ".txt",
] as const;

/** Accepted upload types aligned with the Workspace API's supported skill text types. */
export const ACCEPTED_SKILL_FILE_TYPES: Record<string, string[]> = {
  "text/markdown": [".md", ".markdown"],
  "text/x-python": [".py"],
  "application/javascript": [".js", ".ts"],
  "application/json": [".json"],
  "application/x-yaml": [".yaml", ".yml"],
  "application/x-sh": [".sh"],
  "application/x-powershell": [".ps1"],
  "text/csv": [".csv"],
  "text/plain": [".txt"],
};

const MAX_FILE_PATH_LENGTH = 255;
const MAX_FILE_BYTES = 1024 * 1024;
const WINDOWS_INVALID_PATH_CHARS = ["\\", ":", "?", "*", '"', "<", ">", "|"];
const RESERVED_WINDOWS_NAMES = new Set([
  "CON",
  "PRN",
  "AUX",
  "NUL",
  "CONIN$",
  "CONOUT$",
  ...Array.from({ length: 9 }, (_, index) => `COM${index + 1}`),
  ...Array.from({ length: 9 }, (_, index) => `LPT${index + 1}`),
]);

/**
 * Gets the lowercase extension of a skill file path.
 */
export const getSkillFileExtension = (path: string): string => {
  const baseName = path.split("/").pop() ?? "";
  const dotIndex = baseName.lastIndexOf(".");
  return dotIndex > 0 ? baseName.slice(dotIndex).toLowerCase() : "";
};

/**
 * Checks whether a path uses one of the supported skill text file extensions.
 */
export const isSupportedSkillFile = (path: string): boolean =>
  (SUPPORTED_SKILL_FILE_EXTENSIONS as readonly string[]).includes(getSkillFileExtension(path));

/**
 * Checks whether a file path sits inside a folder path ignoring case.
 */
export const isSkillFileInFolder = (fileName: string, folderPath: string): boolean => {
  const normalizedFolder = folderPath.trim();
  if (!normalizedFolder) return false;
  const fileSegments = fileName.trim().split("/");
  const folderSegments = normalizedFolder.split("/");
  if (fileSegments.length <= folderSegments.length) return false;
  return folderSegments.every(
    (segment, index) => segment.toLowerCase() === fileSegments[index].toLowerCase(),
  );
};

/**
 * Rewrites the folder prefix of a file path, returning paths outside the folder unchanged.
 */
export const buildRenamedSkillFilePath = (
  fileName: string,
  oldFolderPath: string,
  newFolderPath: string,
): string => {
  if (!isSkillFileInFolder(fileName, oldFolderPath)) return fileName;
  const fileSegments = fileName.trim().split("/");
  const oldFolderSegments = oldFolderPath.trim().split("/");
  return [...newFolderPath.trim().split("/"), ...fileSegments.slice(oldFolderSegments.length)].join(
    "/",
  );
};

const isSafePathSegment = (segment: string): boolean => {
  if (segment.length === 0 || segment === "." || segment === "..") return false;
  if (segment.endsWith(".") || segment.endsWith(" ")) return false;
  const deviceName = segment.split(".")[0].replace(/ +$/, "").toUpperCase();
  return !RESERVED_WINDOWS_NAMES.has(deviceName);
};

const getPathFormatError = (path: string, kind: "file" | "folder"): string | null => {
  const label = kind === "file" ? "File" : "Folder";
  if (!path) return `${label} path is required.`;
  if (path.length > MAX_FILE_PATH_LENGTH)
    return `${label} path must be at most ${MAX_FILE_PATH_LENGTH} characters.`;
  if (path.startsWith("/") || path.endsWith("/"))
    return "Use a relative path with no leading or trailing slash.";
  if (path.includes("\\"))
    return kind === "file"
      ? "Use forward slashes in the file path."
      : "Use forward slashes in the folder path.";
  if (path.split("").some((char) => char.charCodeAt(0) < 32 || char.charCodeAt(0) === 127))
    return `${label} path contains invalid control characters.`;
  if (WINDOWS_INVALID_PATH_CHARS.some((char) => path.includes(char)))
    return `${label} path contains characters Windows does not allow (\\ : ? * " < > |).`;
  const segments = path.split("/");
  if (!segments.every(isSafePathSegment))
    return `${label} path segments cannot be '.' or '..', cannot end with a dot or space, and cannot use reserved Windows names.`;
  return null;
};

/**
 * Validates a relative skill file path and optional duplicate path set.
 */
export const validateSkillFilePath = (
  rawPath: string,
  existingPaths: Iterable<string> = [],
): string | null => {
  const path = rawPath.trim();
  const formatError = getPathFormatError(path, "file");
  if (formatError) return formatError;
  if (!isSupportedSkillFile(path))
    return "Unsupported file type. Use Markdown, Python, JavaScript, TypeScript, JSON, YAML, Shell, PowerShell, CSV or plain text.";
  const lowerPath = path.toLowerCase();
  for (const existing of existingPaths) {
    if (existing.trim().toLowerCase() === lowerPath) {
      return `A file named '${path}' already exists in this skill.`;
    }
  }
  return null;
};

/**
 * Validates a folder rename against supported path rules and existing skill files.
 */
export const validateSkillFolderPath = (
  rawFolderPath: string,
  existingFileNames: Iterable<string> = [],
  currentFolderPath: string,
): string | null => {
  const folderPath = rawFolderPath.trim();
  const formatError = getPathFormatError(folderPath, "folder");
  if (formatError) return formatError;

  const oldFolderPath = currentFolderPath.trim();
  const folderLower = folderPath.toLowerCase();
  const oldLower = oldFolderPath.toLowerCase();
  if (folderLower === oldLower) return null;
  if (folderLower.startsWith(`${oldLower}/`)) return "A folder cannot be moved inside itself.";

  const files = Array.from(existingFileNames, (fileName) => fileName.trim());
  for (const fileName of files) {
    if (isSkillFileInFolder(fileName, oldFolderPath)) continue;
    const fileLower = fileName.toLowerCase();
    if (fileLower === folderLower || fileLower.startsWith(`${folderLower}/`)) {
      return `A file or folder named '${folderPath}' already exists in this skill.`;
    }
  }

  for (const fileName of files) {
    if (!isSkillFileInFolder(fileName, oldFolderPath)) continue;
    const renamedPath = buildRenamedSkillFilePath(fileName, oldFolderPath, folderPath);
    if (renamedPath.length > MAX_FILE_PATH_LENGTH) {
      return `Renaming would make file path '${renamedPath}' longer than ${MAX_FILE_PATH_LENGTH} characters.`;
    }
  }

  return null;
};

/**
 * Validates an edited text file body against the per-file size limit.
 */
export const validateSkillFileContent = (content: string): string | null => {
  const bytes = new TextEncoder().encode(content).length;
  if (bytes > MAX_FILE_BYTES) return "File content is too large (max 1 MB per file).";
  return null;
};

/**
 * Checks whether a skill file path is the root SKILL.md, ignoring case.
 */
export const isRootSkillMarkdown = (path: string): boolean => path.toLowerCase() === "skill.md";
