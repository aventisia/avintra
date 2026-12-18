import MarkdownViewer from "@/components/markdown/MarkdownViewer";

import { splitSkillMarkdownFrontMatter } from "../../utils/skill-markdown.util";

/**
 * Rendered Markdown preview with YAML front matter shown as compact metadata.
 */
export const SkillMarkdownPreview = ({ content }: { content: string }) => {
  const { frontMatter, body } = splitSkillMarkdownFrontMatter(content);

  return (
    <div className="p-5">
      {frontMatter && (
        <pre className="mb-5 whitespace-pre-wrap break-words rounded-md border border-line bg-sunken px-3 py-2 font-mono text-xs leading-5 text-muted-foreground">
          {frontMatter}
        </pre>
      )}
      {body.trim().length > 0 && <MarkdownViewer textValue={body} size="base" />}
    </div>
  );
};
