import { CodeEditor } from "@avplatform/ui-editors";
import { Badge } from "@avplatform/ui/badge";
import { cn } from "@avplatform/ui/lib";
import {
  SEGMENTED_TABS_LIST_CLASS,
  SEGMENTED_TABS_TRIGGER_CLASS,
  Tabs,
  TabsList,
  TabsTrigger,
} from "@avplatform/ui/tabs";
import { useMemo, useState } from "react";

import { SkillVersionFileDto } from "../../dtos/skill-version.dto";
import { getSkillFileLanguage, isMarkdownSkillFile } from "../../utils/skill-file-language.util";
import { SkillMarkdownPreview } from "./SkillMarkdownPreview";

/**
 * Read-only viewer for one file captured in a skill version snapshot.
 */
export const SkillVersionFilePane = ({ file }: { file: SkillVersionFileDto }) => {
  const isMarkdown = isMarkdownSkillFile(file.fileName);
  const [mode, setMode] = useState<"edit" | "preview">("preview");
  const language = useMemo(() => getSkillFileLanguage(file.fileName), [file.fileName]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span className="truncate font-mono text-xs font-medium text-ink">{file.fileName}</span>
          <Badge variant="secondary" className="hidden sm:inline-flex">
            {file.fileType || "Text"}
          </Badge>
          {file.isRunnable && <Badge variant="completed">Runnable</Badge>}
        </div>
        {isMarkdown && (
          <Tabs value={mode} onValueChange={(value) => setMode(value as "edit" | "preview")}>
            <TabsList className={cn(SEGMENTED_TABS_LIST_CLASS, "h-7")}>
              <TabsTrigger value="edit" className={cn(SEGMENTED_TABS_TRIGGER_CLASS, "text-xs")}>
                Edit
              </TabsTrigger>
              <TabsTrigger value="preview" className={cn(SEGMENTED_TABS_TRIGGER_CLASS, "text-xs")}>
                Preview
              </TabsTrigger>
            </TabsList>
          </Tabs>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-auto">
        {isMarkdown && mode === "preview" ? (
          <SkillMarkdownPreview content={file.content} />
        ) : (
          <CodeEditor
            value={file.content}
            language={language}
            placeholder=""
            disabled
            className="min-h-full rounded-none border-0"
          />
        )}
      </div>
    </div>
  );
};
