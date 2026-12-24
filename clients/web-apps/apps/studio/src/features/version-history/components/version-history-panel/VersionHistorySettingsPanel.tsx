import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import { ScrollArea } from "@avplatform/ui/scroll";
import { useMemo } from "react";

import {
  DayTimeline,
  DayTimelineCount,
  DayTimelineEntry,
  DayTimelineItem,
  DayTimelineSection,
  DayTimelineSkeleton,
} from "@/components/day-timeline";
import { Panel, PanelContent, PanelHeader, PanelTitle } from "@/components/panel/components/Panel";
import {
  LEFT_DOCK_PANEL_CLASS,
  LEFT_DOCK_PANEL_WIDTH,
  LEFT_DOCK_SCROLL_CLASS,
  LEFT_DOCK_TITLE_CLASS,
} from "@/components/panel/left-dock-panel.constant";

import { PANEL_ID } from "../../constants";
import type { FlowVersionHistoryDto } from "../../dtos/agent-history-dto";
import { groupSettingsHistoryByDay } from "../../utils/settings-history.util";
import VersionHistoryActions from "./version-history-actions";

type VersionHistorySettingsPanelProps = {
  historyList: FlowVersionHistoryDto[] | undefined;
  isLoading: boolean;
  isError: boolean;
  onRetry: () => void;
  selectedId: string | undefined;
  onSelect: (id: string) => void;
};

/** Left dock history for Chat and Voice agents: entry number and saved date/time, no author. */
export const VersionHistorySettingsPanel = ({
  historyList,
  isLoading,
  isError,
  onRetry,
  selectedId,
  onSelect,
}: VersionHistorySettingsPanelProps) => {
  const groupedHistory = useMemo(() => groupSettingsHistoryByDay(historyList), [historyList]);

  return (
    <Panel
      id={PANEL_ID}
      side="left"
      width={LEFT_DOCK_PANEL_WIDTH}
      className={LEFT_DOCK_PANEL_CLASS}
      closeOnEscape={false}
    >
      <PanelHeader>
        <PanelTitle className={LEFT_DOCK_TITLE_CLASS}>Change history</PanelTitle>
      </PanelHeader>
      <PanelContent>
        <ScrollArea className={LEFT_DOCK_SCROLL_CLASS}>
          {isLoading ? (
            <DayTimelineSkeleton label="Loading change history" />
          ) : isError ? (
            <div className="flex flex-col items-start gap-2 px-4 py-3">
              <p className="text-body-sm text-muted-foreground">Could not load change history.</p>
              <Button type="button" variant="outline" size="sm" onClick={onRetry}>
                Retry
              </Button>
            </div>
          ) : groupedHistory.length ? (
            <div className="pb-2">
              <DayTimeline days={groupedHistory} selectedId={selectedId}>
                {groupedHistory.map((section, index) => (
                  <DayTimelineSection
                    key={section.date}
                    day={section.date}
                    startedAt={section.startedAt}
                    isFirst={index === 0}
                    isLast={index === groupedHistory.length - 1}
                    meta={<DayTimelineCount count={section.entries.length} noun="change" />}
                  >
                    {section.entries.map((entry) => (
                      <DayTimelineItem key={entry.id}>
                        <DayTimelineEntry
                          isSelected={entry.id === selectedId}
                          onSelect={() => onSelect(entry.id)}
                          markerClassName={cn(
                            "rounded-full",
                            entry.id === selectedId ? "bg-ink" : "bg-line-strong",
                          )}
                          title={`Entry ${entry.number}`}
                          aside={entry.timeLabel}
                          subtitle={
                            <span className="truncate text-muted-foreground">
                              {entry.dateLabel}
                            </span>
                          }
                          actions={<VersionHistoryActions id={entry.id} />}
                        />
                      </DayTimelineItem>
                    ))}
                  </DayTimelineSection>
                ))}
              </DayTimeline>
            </div>
          ) : (
            <p className="px-4 py-3 text-body-sm text-muted-foreground">
              No change history present
            </p>
          )}
        </ScrollArea>
      </PanelContent>
    </Panel>
  );
};
