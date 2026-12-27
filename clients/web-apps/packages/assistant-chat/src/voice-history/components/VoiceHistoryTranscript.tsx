import { cn } from "@avplatform/ui/lib";
import { useEffect, useRef } from "react";

import { ChatToolCall } from "../../components/chat-tool-call";
import {
  formatVoiceHistoryDateTime,
  formatVoiceHistoryMessageTime,
} from "../voice-history-adapter.util";
import { isVoiceToolError } from "../voice-history-overview.util";
import type { VoiceHistoryItem } from "../voice-history.type";

type Props = {
  items: VoiceHistoryItem[];
  selectedId?: string | null;
  activeId?: string | null;
  onSelect?: (item: VoiceHistoryItem) => void;
};

type ToolResultItem = Extract<VoiceHistoryItem, { kind: "tool_result" }>;

const MessageMeta = ({ createdAt }: { createdAt: string }) => (
  <span className="flex items-center gap-1.5 px-1.5 text-xs text-muted-foreground">
    <time
      dateTime={createdAt}
      title={formatVoiceHistoryDateTime(createdAt)}
      className="tabular-nums"
    >
      {formatVoiceHistoryMessageTime(createdAt)}
    </time>
  </span>
);

const CallerMessage = ({
  item,
  isSelected,
  isActive,
  onSelect,
}: {
  item: Extract<VoiceHistoryItem, { kind: "message" }>;
  isSelected: boolean;
  isActive: boolean;
  onSelect?: (item: VoiceHistoryItem) => void;
}) => (
  <div
    data-selected={isSelected || undefined}
    className="group/message flex w-full flex-col items-end gap-1 pb-2 pt-6 first:pt-2"
  >
    <button
      type="button"
      onClick={() => onSelect?.(item)}
      title="Inspect message"
      className={cn(
        "max-w-[85%] cursor-pointer whitespace-pre-wrap break-words rounded-xl bg-sunken px-4 py-2.5 text-left text-[14.5px] leading-7 text-ink dark:bg-fill",
        isSelected && "ring-1 ring-live",
        isActive && "ring-1 ring-live",
      )}
    >
      <span className="block">{item.text}</span>
    </button>
    <MessageMeta createdAt={item.createdAt} />
  </div>
);

const HumanMessage = ({
  item,
  isSelected,
  isActive,
  onSelect,
}: {
  item: Extract<VoiceHistoryItem, { kind: "message" }>;
  isSelected: boolean;
  isActive: boolean;
  onSelect?: (item: VoiceHistoryItem) => void;
}) => (
  <div
    data-selected={isSelected || undefined}
    className="group/message flex w-full flex-col items-start gap-1 pb-2 pt-6 first:pt-2"
  >
    <span className="px-1 text-xs font-medium uppercase tracking-wide text-[color-mix(in_srgb,#0d9488_75%,var(--ink))]">
      Human executive
    </span>
    <button
      type="button"
      onClick={() => onSelect?.(item)}
      title="Inspect message"
      className={cn(
        "max-w-[85%] cursor-pointer whitespace-pre-wrap break-words rounded-xl rounded-tl-md bg-[color-mix(in_srgb,#0d9488_7%,var(--surface))] px-4 py-2.5 text-left text-[14.5px] leading-7 text-ink",
        isSelected || isActive
          ? "ring-1 ring-live"
          : "ring-1 ring-inset ring-[color-mix(in_srgb,#0d9488_20%,transparent)]",
      )}
    >
      <span className="block">{item.text}</span>
    </button>
    <MessageMeta createdAt={item.createdAt} />
  </div>
);

const AgentMessage = ({
  item,
  isSelected,
  isActive,
  onSelect,
}: {
  item: Extract<VoiceHistoryItem, { kind: "message" }>;
  isSelected: boolean;
  isActive: boolean;
  onSelect?: (item: VoiceHistoryItem) => void;
}) => {
  const agentName =
    item.agent && typeof item.agent.name === "string" && item.agent.name
      ? item.agent.name
      : "Agent";
  return (
    <div data-selected={isSelected || undefined} className="group/message w-full py-2">
      <button
        type="button"
        onClick={() => onSelect?.(item)}
        title="Inspect message"
        className={cn(
          "block w-full cursor-pointer rounded-xl text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
          isSelected && "bg-live/5 ring-1 ring-live",
          isActive && "ring-1 ring-live",
        )}
      >
        <span className="block px-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
          {agentName}
          {item.interrupted ? (
            <span className="ml-2 rounded-full border border-warn/30 bg-warn/10 px-1.5 py-px font-medium normal-case text-warn">
              interrupted
            </span>
          ) : null}
        </span>
        <span className="block whitespace-pre-wrap break-words px-1 text-[14.5px] leading-7 text-ink">
          {item.text}
        </span>
        <span className="mt-1 block">
          <MessageMeta createdAt={item.createdAt} />
        </span>
      </button>
    </div>
  );
};

const HandoverDivider = ({
  item,
  isSelected,
  onSelect,
}: {
  item: Extract<VoiceHistoryItem, { kind: "handover" }>;
  isSelected: boolean;
  onSelect?: (item: VoiceHistoryItem) => void;
}) => (
  <button
    type="button"
    data-selected={isSelected || undefined}
    onClick={() => onSelect?.(item)}
    title={formatVoiceHistoryDateTime(item.createdAt)}
    className={cn(
      "my-2 flex w-full cursor-pointer items-center gap-2 rounded-md text-2xs uppercase tracking-wide text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
      isSelected && "text-ink ring-1 ring-live",
    )}
  >
    <span aria-hidden="true" className="h-px flex-1 bg-line" />
    <span className="shrink-0">
      {item.fromName} handed over to {item.toName}
      <span className="tabular-nums normal-case tracking-normal">
        {" "}
        · {formatVoiceHistoryMessageTime(item.createdAt)}
      </span>
    </span>
    <span aria-hidden="true" className="h-px flex-1 bg-line" />
  </button>
);

const HumanHandoffDivider = ({
  item,
  isSelected,
  isActive,
  onSelect,
}: {
  item: Extract<VoiceHistoryItem, { kind: "human_handoff" }>;
  isSelected: boolean;
  isActive: boolean;
  onSelect?: (item: VoiceHistoryItem) => void;
}) => (
  <button
    type="button"
    data-selected={isSelected || undefined}
    onClick={() => onSelect?.(item)}
    title={formatVoiceHistoryDateTime(item.createdAt)}
    className={cn(
      "my-2 flex w-full cursor-pointer items-center gap-2 rounded-md text-2xs uppercase tracking-wide text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
      isSelected && "text-ink ring-1 ring-live",
      isActive && "ring-1 ring-live",
    )}
  >
    <span aria-hidden="true" className="h-px flex-1 bg-line" />
    <span className="shrink-0">
      {item.text}
      <span className="tabular-nums normal-case tracking-normal">
        {" "}
        · {formatVoiceHistoryMessageTime(item.createdAt)}
      </span>
    </span>
    <span aria-hidden="true" className="h-px flex-1 bg-line" />
  </button>
);

const ToolRow = ({
  call,
  result,
  isSelected,
  isActive,
  onSelect,
}: {
  call: Extract<VoiceHistoryItem, { kind: "tool_call" }>;
  result: ToolResultItem | undefined;
  isSelected: boolean;
  isActive: boolean;
  onSelect?: (item: VoiceHistoryItem) => void;
}) => (
  <div
    data-selected={isSelected || undefined}
    className={cn(
      "w-full rounded-xl py-1",
      (isSelected || isActive) && "bg-live/5 ring-1 ring-live",
    )}
  >
    <ChatToolCall
      toolName={call.name}
      args={call.args ?? undefined}
      result={result?.output ?? ""}
      isError={isVoiceToolError(result?.status ?? call.status)}
    />
    <button
      type="button"
      onClick={() => onSelect?.(call)}
      title={formatVoiceHistoryDateTime(call.createdAt)}
      className="mt-1 flex cursor-pointer items-center gap-1.5 px-1 text-xs text-muted-foreground"
    >
      <time dateTime={call.createdAt} className="tabular-nums">
        {formatVoiceHistoryMessageTime(call.createdAt)}
      </time>
      {result?.status ? <span>· {result.status}</span> : null}
      {result?.durationMs != null ? (
        <span className="tabular-nums">· {result.durationMs}ms</span>
      ) : null}
    </button>
  </div>
);

export const VoiceHistoryTranscript = ({ items, selectedId, activeId, onSelect }: Props) => {
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (selectedId)
      listRef.current?.querySelector("[data-selected]")?.scrollIntoView({ block: "nearest" });
  }, [selectedId]);

  if (!items.length) {
    return <p className="text-body-sm text-muted-foreground">No messages recorded</p>;
  }

  const resultsByCallId = new Map<string, ToolResultItem>();
  for (const item of items) {
    if (item.kind === "tool_result") resultsByCallId.set(item.callId, item);
  }
  const renderedResultCallIds = new Set<string>();

  return (
    <div ref={listRef} className="mx-auto flex w-full max-w-[46rem] flex-col">
      {items.map((item) => {
        const isSelected = item.id === selectedId;
        const isActive = item.id === activeId;
        if (item.kind === "message") {
          if (item.speaker === "caller") {
            return (
              <CallerMessage
                key={item.id}
                item={item}
                isSelected={isSelected}
                isActive={isActive}
                onSelect={onSelect}
              />
            );
          }
          if (item.speaker === "human") {
            return (
              <HumanMessage
                key={item.id}
                item={item}
                isSelected={isSelected}
                isActive={isActive}
                onSelect={onSelect}
              />
            );
          }
          return (
            <AgentMessage
              key={item.id}
              item={item}
              isSelected={isSelected}
              isActive={isActive}
              onSelect={onSelect}
            />
          );
        }
        if (item.kind === "human_handoff") {
          return (
            <HumanHandoffDivider
              key={item.id}
              item={item}
              isSelected={isSelected}
              isActive={isActive}
              onSelect={onSelect}
            />
          );
        }
        if (item.kind === "handover") {
          return (
            <HandoverDivider
              key={item.id}
              item={item}
              isSelected={isSelected}
              onSelect={onSelect}
            />
          );
        }
        if (item.kind === "tool_call") {
          const result = resultsByCallId.get(item.callId);
          if (result) renderedResultCallIds.add(item.callId);
          const pairSelected = isSelected || (result != null && result.id === selectedId);
          const pairActive = isActive || (result != null && result.id === activeId);
          return (
            <ToolRow
              key={item.id}
              call={item}
              result={result}
              isSelected={pairSelected}
              isActive={pairActive}
              onSelect={onSelect}
            />
          );
        }
        if (item.kind === "tool_result") {
          if (renderedResultCallIds.has(item.callId)) return null;
          return (
            <ToolRow
              key={item.id}
              call={{
                kind: "tool_call",
                id: item.id,
                callId: item.callId,
                name: item.name,
                args: null,
                status: item.status,
                turnId: null,
                agent: null,
                createdAt: item.createdAt,
                elapsedMs: item.elapsedMs,
              }}
              result={item}
              isSelected={isSelected}
              isActive={isActive}
              onSelect={onSelect}
            />
          );
        }
        return (
          <p
            key={item.id}
            data-selected={isSelected || undefined}
            className={cn(
              "py-2 text-center text-2xs text-muted-foreground",
              isSelected && "text-ink",
            )}
          >
            {item.text}
          </p>
        );
      })}
    </div>
  );
};
