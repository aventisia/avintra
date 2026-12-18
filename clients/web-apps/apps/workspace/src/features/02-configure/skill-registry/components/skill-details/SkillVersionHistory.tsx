import { EmptyState } from "@avplatform/ui";
import { Badge } from "@avplatform/ui/badge";
import { cn } from "@avplatform/ui/lib";
import { formatDate } from "@avplatform/ui/utils";
import { useEffect, useState } from "react";

import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/react-toolkit/ui/resizable";

import { SkillVersionDto } from "../../dtos/skill-version.dto";
import { useFetchSkillVersions } from "../../hooks/useFetchSkillVersions.hook";
import { SkillVersionPreview } from "./SkillVersionPreview";

const EMPTY_VERSIONS: SkillVersionDto[] = [];

type SkillVersionHistoryProps = {
  skillId: string;
  canManageFiles: boolean;
  locked: boolean;
};

/**
 * Version history list and read-only snapshot preview for a skill.
 */
export const SkillVersionHistory = ({
  skillId,
  canManageFiles,
  locked,
}: SkillVersionHistoryProps) => {
  const { data: versionsResponse, isLoading, isError } = useFetchSkillVersions(skillId);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const versionsData = versionsResponse?.data;
  const versions = versionsData ?? EMPTY_VERSIONS;

  useEffect(() => {
    if (!versionsData) return;
    setSelectedVersionId((current) => {
      if (current && versionsData.some((version) => version.id === current)) return current;
      return versionsData.find((version) => version.isCurrent)?.id ?? versionsData[0]?.id ?? null;
    });
  }, [versionsData]);

  return (
    <ResizablePanelGroup
      orientation="horizontal"
      className="min-h-0 flex-1 overflow-hidden rounded-lg border border-line bg-surface"
    >
      <ResizablePanel
        id="skill-versions-list"
        defaultSize="31%"
        minSize="24%"
        maxSize="45%"
        className="flex min-h-0 flex-col"
      >
        <div className="flex items-center justify-between border-b border-line px-3 py-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Versions
          </span>
          <span className="rounded-sm bg-sunken px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
            {versions.length}
          </span>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {isLoading ? (
            <div className="p-4 text-sm text-muted-foreground">Loading versions...</div>
          ) : isError ? (
            <div className="p-4 text-sm text-bad">Failed to load version history.</div>
          ) : versions.length === 0 ? (
            <div className="p-4 text-sm text-muted-foreground">
              No versions yet. A version is recorded with the next change.
            </div>
          ) : (
            versions.map((version) => {
              const isSelected = version.id === selectedVersionId;
              return (
                <button
                  key={version.id}
                  type="button"
                  aria-pressed={isSelected}
                  className={cn(
                    "block w-full border-b border-line px-3 py-2.5 text-left transition-colors hover:bg-hover",
                    isSelected && "bg-selected",
                  )}
                  onClick={() => setSelectedVersionId(version.id)}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-medium text-muted-foreground">
                      v{version.versionNumber}
                    </span>
                    {version.isCurrent && <Badge variant="completed">Current</Badge>}
                  </div>
                  <p className="mt-1 text-[13px] font-medium text-ink">{version.changeSummary}</p>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    {version.createdBy || "Unknown"} · {formatDate(version.createdOn, true)}
                  </p>
                </button>
              );
            })
          )}
        </div>
      </ResizablePanel>
      <ResizableHandle />
      <ResizablePanel id="skill-version-preview" minSize="45%" className="min-h-0 min-w-0">
        {selectedVersionId ? (
          <SkillVersionPreview
            key={selectedVersionId}
            skillId={skillId}
            versionId={selectedVersionId}
            versions={versions}
            canManageFiles={canManageFiles}
            locked={locked}
          />
        ) : (
          <div className="grid h-full place-items-center p-6">
            <EmptyState
              primaryMessage="No version selected"
              secondaryMessage={
                versions.length > 0
                  ? "Select a version to preview its skill details and files."
                  : "Versions appear here after the skill is created or changed."
              }
            />
          </div>
        )}
      </ResizablePanel>
    </ResizablePanelGroup>
  );
};
