import { Badge, type BadgeProps } from "@avplatform/ui/badge";
import {
  HoverCard,
  HoverCardContent,
  HoverCardPortal,
  HoverCardTrigger,
} from "@avplatform/ui/hover-card";
import { cn } from "@avplatform/ui/lib";
import { formatDate } from "@avplatform/ui/utils";
import {
  ClockCounterClockwiseIcon,
  type Icon,
  PencilSimpleIcon,
  ProhibitIcon,
  RocketIcon,
} from "@phosphor-icons/react";
import { formatDistanceToNow } from "date-fns";
import { useId, useState } from "react";

import { AgentAvatar } from "@/components/AgentAvatar";
import { AGENT_TYPES } from "@/features/01-build/flows-table/constants/agent-attributes.constant";
import {
  FlowVersionStatusDto,
  FlowVersionStatusEnum,
} from "@/features/01-build/flows-table/dtos/flows-table-dto";

/** Link style of an agent name; add `text-ink`, or `text-muted-foreground` for an inactive agent. */
export const AGENT_NAME_LINK_CLASS =
  "min-w-0 truncate rounded-sm font-semibold outline-none transition-colors hover:text-primary-text focus-visible:ring-2 focus-visible:ring-focus";

type AgentTypeAvatarProps = {
  type?: string;
  isMuted?: boolean;
};

/**
 * Agent tile with the icon and tint of its type.
 */
export const AgentTypeAvatar = ({ type, isMuted }: AgentTypeAvatarProps) => {
  const agentType = AGENT_TYPES.find((option) => option.value === type);

  return (
    <AgentAvatar
      size="sm"
      Icon={agentType?.icon}
      className={cn("size-[30px] rounded-md", agentType?.tint, isMuted && "opacity-50 grayscale")}
    />
  );
};

type StatusMeta = {
  Icon: Icon;
  iconClass: string;
  badgeVariant: BadgeProps["variant"];
};

const STATUS_META: Record<FlowVersionStatusEnum, StatusMeta> = {
  Published: {
    Icon: RocketIcon,
    iconClass: "border-ok/25 bg-ok/10 text-ok",
    badgeVariant: "completed",
  },
  Draft: {
    Icon: PencilSimpleIcon,
    iconClass: "border-line bg-sunken text-muted-foreground",
    badgeVariant: "draft",
  },
  Disabled: {
    Icon: ProhibitIcon,
    iconClass: "border-bad/25 bg-bad/10 text-bad",
    badgeVariant: "destructive",
  },
};

const getStatusMeta = (status: FlowVersionStatusEnum): StatusMeta =>
  STATUS_META[status] ?? STATUS_META.Draft;

type AgentVersionProps = {
  versionNumber?: number | string;
  lastModifiedOn?: Date | string;
  versionCount?: number | null;
  versionStatuses?: FlowVersionStatusDto[] | null;
};

/**
 * Agent version number; with multiple visible versions, a history icon and a version-history hover
 * card on hover or focus, and otherwise its last update time on hover.
 */
export const AgentVersion = ({
  versionNumber,
  lastModifiedOn,
  versionCount,
  versionStatuses,
}: AgentVersionProps) => {
  const [isOpen, setIsOpen] = useState(false);
  const cardId = useId();
  const statuses = versionStatuses ?? [];
  const count = versionCount ?? statuses.length;
  const hasHistory = count > 1 && statuses.length > 0;
  const updatedTitle = lastModifiedOn
    ? `Updated ${formatDistanceToNow(lastModifiedOn, { addSuffix: true })} (${formatDate(lastModifiedOn, true)})`
    : undefined;

  const versionLabel = (
    <span
      tabIndex={hasHistory ? 0 : undefined}
      aria-describedby={hasHistory && isOpen ? cardId : undefined}
      className={cn(
        "inline-flex shrink-0 items-center gap-1 font-mono text-[11.5px] tabular-nums text-muted-foreground",
        hasHistory &&
          "rounded-sm outline-none transition-colors hover:text-ink focus-visible:ring-2 focus-visible:ring-focus",
      )}
      title={hasHistory ? undefined : updatedTitle}
    >
      v{versionNumber}
      {hasHistory && <ClockCounterClockwiseIcon aria-hidden="true" className="size-3 shrink-0" />}
    </span>
  );

  if (!hasHistory) return versionLabel;

  return (
    <HoverCard open={isOpen} onOpenChange={setIsOpen} openDelay={120} closeDelay={140}>
      <HoverCardTrigger asChild>{versionLabel}</HoverCardTrigger>
      <HoverCardPortal>
        <HoverCardContent
          id={cardId}
          role="tooltip"
          align="start"
          sideOffset={8}
          collisionPadding={12}
          className="w-[276px] overflow-hidden rounded-lg bg-surface p-0 text-ink shadow-pop ring-1 ring-line"
        >
          <div className="relative overflow-hidden border-b border-line px-3.5 py-3">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 bg-gradient-to-br from-primary/10 via-primary/[0.03] to-transparent"
            />
            <div className="relative flex items-center justify-between gap-3">
              <div className="flex min-w-0 items-center gap-2.5">
                <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary-text ring-1 ring-inset ring-primary/20">
                  <ClockCounterClockwiseIcon className="size-4" weight="bold" />
                </span>
                <div className="min-w-0">
                  <div className="text-body-sm font-semibold text-ink">Version history</div>
                  <div className="text-hint text-muted-foreground">Newest first</div>
                </div>
              </div>
              <Badge variant="outline" className="shrink-0 tabular-nums">
                {count} total
              </Badge>
            </div>
          </div>

          <ul className="max-h-64 overflow-y-auto p-1.5">
            {statuses.map((version, index) => {
              const meta = getStatusMeta(version.status);
              const StatusIcon = meta.Icon;

              return (
                <li
                  key={version.versionNumber}
                  className="flex items-center justify-between gap-3 rounded-lg px-2 py-1.5 transition-colors hover:bg-hover"
                >
                  <div className="flex min-w-0 items-center gap-2.5">
                    <span
                      aria-hidden="true"
                      className={cn(
                        "grid size-7 shrink-0 place-items-center rounded-md border",
                        meta.iconClass,
                      )}
                    >
                      <StatusIcon className="size-3.5" weight="fill" />
                    </span>
                    <div className="flex min-w-0 items-center gap-1.5">
                      <span className="truncate text-body-sm font-medium text-ink">
                        Version {version.versionNumber}
                      </span>
                      {index === 0 && (
                        <Badge variant="primary" className="shrink-0">
                          Latest
                        </Badge>
                      )}
                    </div>
                  </div>
                  <Badge variant={meta.badgeVariant} className="shrink-0">
                    {version.status}
                  </Badge>
                </li>
              );
            })}
          </ul>
        </HoverCardContent>
      </HoverCardPortal>
    </HoverCard>
  );
};

/**
 * Green dot and "Published" label shown beside a published agent's version.
 */
export const AgentPublishedMark = () => (
  <span className="inline-flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground">
    <span className="size-1.5 rounded-full bg-ok" />
    Published
  </span>
);
