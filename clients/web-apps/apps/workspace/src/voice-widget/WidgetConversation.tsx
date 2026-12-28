import { formatVoiceHandoverStatus } from "@avplatform/assistant-chat/voice";
import type { VoiceCaptionTurn } from "@avplatform/voice-client";
import {
  CircleNotchIcon,
  SparkleIcon,
  UserIcon,
  WaveformIcon,
  WrenchIcon,
} from "@phosphor-icons/react";
import { memo, useEffect, useRef } from "react";

const WidgetHandover = ({ turn }: { turn: VoiceCaptionTurn }) => {
  if (!turn.handover) return null;
  const isFailure = turn.handover.phase === "failed";
  return (
    <div className="vw-handover" data-tone={isFailure ? "bad" : undefined}>
      <span className="vw-handover-line" aria-hidden="true" />
      <span role={isFailure ? "alert" : "status"}>{formatVoiceHandoverStatus(turn.handover)}</span>
      <span className="vw-handover-line" aria-hidden="true" />
    </div>
  );
};

const WidgetMessage = memo(function WidgetMessage({
  turn,
  agentName,
}: {
  turn: VoiceCaptionTurn;
  agentName: string;
}) {
  const isAgent = turn.speaker === "agent";
  const isHuman = turn.speaker === "human";
  const isWorking = !turn.text && Boolean(turn.toolCalls?.length || turn.skillCalls?.length);

  if (!turn.text && !isWorking) return <WidgetHandover turn={turn} />;

  return (
    <>
      <WidgetHandover turn={turn} />
      <div className="vw-turn" data-speaker={turn.speaker}>
        <span
          className="vw-turn-avatar"
          data-tone={isAgent ? "primary" : isHuman ? "human" : "neutral"}
          aria-hidden="true"
        >
          {isAgent ? <WaveformIcon /> : <UserIcon />}
        </span>
        <div className="vw-turn-body">
          <span className="vw-turn-name">
            {isAgent ? turn.agent?.name || agentName : isHuman ? "Human executive" : "You"}
          </span>
          {turn.skillCalls?.length ? (
            <div className="vw-chips">
              {turn.skillCalls.map((skill, index) => (
                <span key={`${skill}-${index}`} className="vw-chip" data-kind="skill">
                  <SparkleIcon aria-hidden="true" weight="fill" className="vw-chip-icon" />
                  {skill}
                </span>
              ))}
            </div>
          ) : null}
          {turn.toolCalls?.length ? (
            <div className="vw-chips">
              {turn.toolCalls.map((tool, index) => (
                <span key={`${tool.name}-${index}`} className="vw-chip" data-kind="tool">
                  {tool.isRunning ? (
                    <CircleNotchIcon aria-hidden="true" className="vw-chip-icon vw-spin" />
                  ) : (
                    <WrenchIcon aria-hidden="true" className="vw-chip-icon" />
                  )}
                  {tool.name}
                  <span className="vw-chip-meta">
                    {tool.isRunning
                      ? "running…"
                      : tool.durationMs !== undefined
                        ? `${tool.durationMs} ms`
                        : "called"}
                  </span>
                </span>
              ))}
            </div>
          ) : null}
          {isWorking ? (
            <p className="vw-bubble" data-working="true">
              <CircleNotchIcon aria-hidden="true" className="vw-spin" />
              Working on it…
            </p>
          ) : (
            <p className="vw-bubble" data-interim={turn.isInterim ? "true" : undefined}>
              {turn.text}
              {turn.isInterim ? (
                <span className="vw-dots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
              ) : null}
            </p>
          )}
        </div>
      </div>
    </>
  );
});

const lastFinalCaption = (turns: VoiceCaptionTurn[], agentName: string) => {
  for (let index = turns.length - 1; index >= 0; index -= 1) {
    const turn = turns[index];
    if (turn.isInterim || !turn.text) continue;
    const label =
      turn.speaker === "agent"
        ? turn.agent?.name || agentName
        : turn.speaker === "human"
          ? "Human executive"
          : "You";
    return `${label}: ${turn.text}`;
  }
  return "";
};

export type WidgetConversationProps = {
  turns: VoiceCaptionTurn[];
  agentName: string;
  emptyHint: string;
};

export const WidgetConversation = memo(function WidgetConversation({
  turns,
  agentName,
  emptyHint,
}: WidgetConversationProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const isAtBottomRef = useRef(true);
  const hasVisibleTurn = turns.some(
    (turn) => turn.text || turn.handover || turn.toolCalls?.length || turn.skillCalls?.length,
  );

  useEffect(() => {
    if (!isAtBottomRef.current) return;
    const frame = requestAnimationFrame(() => {
      const scroller = scrollRef.current;
      if (scroller && isAtBottomRef.current) scroller.scrollTop = scroller.scrollHeight;
    });
    return () => cancelAnimationFrame(frame);
  }, [turns]);

  return (
    <>
      <p className="vw-sr-only" aria-live="polite">
        {lastFinalCaption(turns, agentName)}
      </p>
      <div
        ref={scrollRef}
        className="vw-conversation"
        role="log"
        aria-label="Conversation"
        aria-live="off"
        onScroll={(event) => {
          const scroller = event.currentTarget;
          isAtBottomRef.current =
            scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 48;
        }}
      >
        {hasVisibleTurn ? (
          turns.map((turn) => <WidgetMessage key={turn.id} turn={turn} agentName={agentName} />)
        ) : (
          <p className="vw-empty">{emptyHint}</p>
        )}
      </div>
    </>
  );
});
