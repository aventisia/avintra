import { formatVoiceHandoverStatus } from "@avplatform/assistant-chat/voice";
import type { VoiceCaptionTurn } from "@avplatform/voice-client";
import { CircleNotchIcon } from "@phosphor-icons/react";
import { memo, useEffect, useRef } from "react";

const WidgetMessage = memo(function WidgetMessage({
  turn,
  agentName,
}: {
  turn: VoiceCaptionTurn;
  agentName: string;
}) {
  const handover = turn.handover ? (
    <p
      className="vw-system"
      data-tone={turn.handover.phase === "failed" ? "bad" : undefined}
      role={turn.handover.phase === "failed" ? "alert" : "status"}
    >
      {formatVoiceHandoverStatus(turn.handover)}
    </p>
  ) : null;
  const isWorking = !turn.text && Boolean(turn.toolCalls?.length || turn.skillCalls?.length);

  if (!turn.text && !isWorking) return handover;

  return (
    <>
      {handover}
      <div className="vw-message" data-speaker={turn.speaker}>
        <span className="vw-speaker">
          {turn.speaker === "agent" ? turn.agent?.name || agentName : "You"}
        </span>
        <p
          className="vw-bubble"
          data-interim={turn.isInterim ? "true" : undefined}
          data-working={isWorking ? "true" : undefined}
        >
          {isWorking ? (
            <>
              <CircleNotchIcon aria-hidden="true" className="vw-spin" />
              Working on it…
            </>
          ) : (
            turn.text
          )}
        </p>
      </div>
    </>
  );
});

const lastFinalCaption = (turns: VoiceCaptionTurn[], agentName: string) => {
  for (let index = turns.length - 1; index >= 0; index -= 1) {
    const turn = turns[index];
    if (turn.isInterim || !turn.text) continue;
    return `${turn.speaker === "agent" ? turn.agent?.name || agentName : "You"}: ${turn.text}`;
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
