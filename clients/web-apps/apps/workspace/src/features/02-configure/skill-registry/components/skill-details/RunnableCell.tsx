import { Badge } from "@avplatform/ui/badge";

import { SkillFileDto } from "../../dtos/skill-file.dto";

/** A skill file's runnable marker and the packages and timeout it needs. */
export const RunnableCell = ({ file }: { file: SkillFileDto }) => {
  if (!file.isRunnable) return <span className="text-xs text-muted-foreground">-</span>;

  const needs = [
    file.runnablePackages,
    file.runnableTimeoutSeconds ? `${file.runnableTimeoutSeconds}s` : null,
  ].filter(Boolean);

  return (
    <div className="space-y-1">
      <Badge variant="completed">Runnable</Badge>
      {needs.length > 0 && (
        <div
          className="max-w-40 truncate text-[11px] text-muted-foreground"
          title={needs.join(" · ")}
        >
          {needs.join(" · ")}
        </div>
      )}
    </div>
  );
};
