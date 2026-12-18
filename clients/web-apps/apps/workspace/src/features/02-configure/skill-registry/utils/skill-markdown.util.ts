/**
 * Splits leading YAML front matter from a Markdown document, returning the raw
 * front-matter text without its `---` delimiters and the remaining body.
 */
export const splitSkillMarkdownFrontMatter = (
  content: string,
): { frontMatter: string | null; body: string } => {
  const normalized = content.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const withoutBom = normalized.startsWith("\uFEFF") ? normalized.slice(1) : normalized;
  const lines = withoutBom.split("\n");

  let startIndex = 0;
  while (startIndex < lines.length && lines[startIndex].trim() === "") startIndex++;
  if (startIndex >= lines.length || lines[startIndex].trim() !== "---") {
    return { frontMatter: null, body: normalized };
  }

  let endIndex = -1;
  for (let index = startIndex + 1; index < lines.length; index++) {
    if (lines[index].trim() === "---") {
      endIndex = index;
      break;
    }
  }
  if (endIndex < 0) return { frontMatter: null, body: normalized };

  const frontMatter = lines.slice(startIndex + 1, endIndex).join("\n");
  const body = lines
    .slice(endIndex + 1)
    .join("\n")
    .replace(/^\n+/, "");
  return {
    frontMatter: frontMatter.trim().length > 0 ? frontMatter : null,
    body,
  };
};
