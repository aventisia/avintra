import {
  VOICE_CONSENT_LABELS,
  formatVoiceEscalationStatus,
  formatVoiceHandoverStatus,
  useLiveVoiceCall,
} from "@avplatform/assistant-chat/voice";
import type { VoiceCallState } from "@avplatform/voice-client";
import {
  MicrophoneIcon,
  MicrophoneSlashIcon,
  PhoneDisconnectIcon,
  PhoneIcon,
  SpeakerHighIcon,
  XIcon,
} from "@phosphor-icons/react";
import { memo, useDeferredValue, useEffect, useState } from "react";

import { WidgetConversation } from "./WidgetConversation";
import { type WidgetConfig, closeWidget, readWidgetBootstrap } from "./widget-config.util";

type WidgetPanelState = "idle" | "open" | "closed";
type StatusTone = "idle" | "live" | "warn" | "bad" | "muted";

const STATE_LABELS: Record<VoiceCallState, string> = {
  idle: "Ready when you are",
  connecting: "Connecting…",
  listening: "Listening",
  thinking: "Thinking…",
  speaking: "Speaking",
  transferred: "A person is handling this call",
  ended: "Call ended",
  error: "Could not connect",
};

const formatCallTime = (ms: number) => {
  const totalSeconds = Math.floor(ms / 1000);
  return `${Math.floor(totalSeconds / 60)}:${String(totalSeconds % 60).padStart(2, "0")}`;
};

const getStatusLabel = (
  state: VoiceCallState,
  isReconnecting: boolean,
  isMuted: boolean,
  isActive: boolean,
) => {
  if (isReconnecting) return "Reconnecting…";
  if (isMuted && isActive) return "Muted";
  return STATE_LABELS[state];
};

const getStatusTone = (
  state: VoiceCallState,
  isReconnecting: boolean,
  isMuted: boolean,
  isActive: boolean,
): StatusTone => {
  if (state === "error") return "bad";
  if (isReconnecting) return "warn";
  if (isMuted && isActive) return "muted";
  if (state === "idle" || state === "ended") return "idle";
  return "live";
};

const getEmptyHint = (state: VoiceCallState, agentName: string) => {
  switch (state) {
    case "connecting":
      return `Connecting you with ${agentName}…`;
    case "listening":
      return `Go ahead — ${agentName} is listening.`;
    case "thinking":
      return `${agentName} is thinking…`;
    case "speaking":
      return `${agentName} is speaking…`;
    case "transferred":
      return "A person is handling this call.";
    case "ended":
      return "Call ended. Start again to keep talking.";
    case "error":
      return "The call could not connect. Use Call again to retry.";
    default:
      return `Start a call to talk with ${agentName}.`;
  }
};

const CallTimer = memo(function CallTimer({ ms }: { ms: number }) {
  return <span className="vw-timer">{formatCallTime(ms)}</span>;
});

const WidgetCall = ({
  config,
  panelState,
}: {
  config: WidgetConfig;
  panelState: WidgetPanelState;
}) => {
  const [isClosed, setIsClosed] = useState(false);
  const call = useLiveVoiceCall({
    flowVersionId: "widget",
    mode: "live",
    createSession: (_request, signal) =>
      import("./widget-session.apis").then((apis) => apis.createWidgetVoiceSession(config, signal)),
    endSession: (conversationId) =>
      import("./widget-session.apis").then((apis) =>
        apis.endWidgetVoiceSession(config, conversationId),
      ),
  });
  const { start, end } = call;

  useEffect(() => {
    if (panelState === "closed" && call.isActive) end();
  }, [panelState, call.isActive, end]);

  const displayState = call.state;
  const statusLabel = getStatusLabel(
    displayState,
    call.isReconnecting,
    call.isMuted,
    call.isActive,
  );
  const statusTone = getStatusTone(displayState, call.isReconnecting, call.isMuted, call.isActive);
  const audioConsent = call.consents.audio_recording;
  const isRecording = call.isActive && audioConsent?.decision === "granted";
  const deferredTurns = useDeferredValue(call.turns);

  const close = () => {
    if (call.isActive) end();
    setIsClosed(true);
    closeWidget(config.hostOrigin);
  };

  if (isClosed || panelState === "closed") return null;

  return (
    <div className="vw-root">
      <header className="vw-header">
        <span className="vw-avatar" aria-hidden="true">
          <MicrophoneIcon />
        </span>
        <div className="vw-heading">
          <p className="vw-title">{config.title}</p>
          <div className="vw-status-line">
            <span className="vw-status-dot" data-tone={statusTone} aria-hidden="true" />
            <span className="vw-status-text" aria-live="polite">
              {statusLabel}
            </span>
            {isRecording && (
              <>
                <span className="vw-separator" aria-hidden="true">
                  ·
                </span>
                <span className="vw-recording">
                  <span className="vw-recording-dot" aria-hidden="true" />
                  Recording
                </span>
              </>
            )}
          </div>
        </div>
        {call.callMs > 0 && <CallTimer ms={call.callMs} />}
        <button
          type="button"
          className="vw-icon-button"
          aria-label="Close voice assistant"
          onClick={close}
        >
          <XIcon aria-hidden="true" />
        </button>
      </header>

      <main className="vw-main">
        {(call.error ||
          call.escalation ||
          call.handover ||
          call.needsAudioResume ||
          (call.isActive && audioConsent && audioConsent.decision !== "granted")) && (
          <div className="vw-notices">
            {call.error && (
              <p className="vw-notice" data-tone="bad" role="alert">
                {call.error.message}
              </p>
            )}
            {call.escalation && (
              <p
                className="vw-notice"
                data-tone={call.escalation.phase === "failed" ? "bad" : undefined}
                role={call.escalation.phase === "failed" ? "alert" : "status"}
              >
                {formatVoiceEscalationStatus(call.escalation)}
              </p>
            )}
            {call.handover && (
              <p
                className="vw-notice"
                data-tone={call.handover.phase === "failed" ? "bad" : undefined}
                role={call.handover.phase === "failed" ? "alert" : "status"}
              >
                {formatVoiceHandoverStatus(call.handover)}
              </p>
            )}
            {call.isActive && audioConsent && audioConsent.decision !== "granted" && (
              <p className="vw-notice">{VOICE_CONSENT_LABELS[audioConsent.decision]}</p>
            )}
            {call.needsAudioResume && (
              <button type="button" className="vw-resume" onClick={call.resumeAudio}>
                <SpeakerHighIcon aria-hidden="true" />
                Tap to hear the agent
              </button>
            )}
          </div>
        )}
        <WidgetConversation
          turns={deferredTurns}
          agentName={config.title}
          emptyHint={getEmptyHint(displayState, config.title)}
        />
      </main>

      <footer className="vw-dock">
        {!call.isActive && (
          <div className="vw-mic-row">
            <span className="vw-mic-icon" aria-hidden="true">
              <MicrophoneSlashIcon />
            </span>
            <span className="vw-mic-label">Microphone off</span>
          </div>
        )}
        <div className="vw-actions">
          {call.isActive ? (
            <>
              <button
                type="button"
                className="vw-btn vw-btn-secondary"
                aria-pressed={call.isMuted}
                aria-label={call.isMuted ? "Unmute microphone" : "Mute microphone"}
                disabled={displayState === "connecting" || !call.isActive}
                onClick={call.toggleMute}
              >
                {call.isMuted ? (
                  <MicrophoneSlashIcon aria-hidden="true" />
                ) : (
                  <MicrophoneIcon aria-hidden="true" />
                )}
                {call.isMuted ? "Unmute" : "Mute"}
              </button>
              <button type="button" className="vw-btn vw-btn-danger" onClick={end}>
                <PhoneDisconnectIcon aria-hidden="true" />
                End call
              </button>
            </>
          ) : (
            <button
              type="button"
              className="vw-btn vw-btn-primary vw-btn-wide"
              disabled={displayState === "connecting"}
              onClick={start}
            >
              <PhoneIcon aria-hidden="true" />
              {displayState === "ended" || displayState === "error" ? "Call again" : "Start call"}
            </button>
          )}
        </div>
        <p className="vw-brand">Powered by Avintra</p>
      </footer>
    </div>
  );
};

const SetupIssue = ({ issue }: { issue: string }) => (
  <div className="vw-setup">
    <div>
      <p className="vw-setup-title" role="alert">
        Voice assistant unavailable
      </p>
      <p className="vw-setup-message">{issue}</p>
    </div>
  </div>
);

export const VoiceWidgetApp = () => {
  const [bootstrap] = useState(readWidgetBootstrap);
  const [panelState, setPanelState] = useState<WidgetPanelState>("idle");
  const config = bootstrap.config;

  useEffect(() => {
    const warm = () => {
      void import("@avplatform/voice-client/client");
      void import("./widget-session.apis");
    };
    if (typeof window.requestIdleCallback === "function") {
      const handle = window.requestIdleCallback(warm, { timeout: 2000 });
      return () => window.cancelIdleCallback(handle);
    }
    const handle = window.setTimeout(warm, 500);
    return () => window.clearTimeout(handle);
  }, []);

  useEffect(() => {
    if (!config) return;

    const onMessage = (event: MessageEvent) => {
      if (event.origin !== config.hostOrigin) return;
      if (event.source !== window.parent) return;
      if (event.data?.type === "avintra-voice-widget:open") setPanelState("open");
      if (event.data?.type === "avintra-voice-widget:hide") setPanelState("closed");
    };
    window.addEventListener("message", onMessage);
    window.parent.postMessage({ type: "avintra-voice-widget:ready" }, config.hostOrigin);
    return () => window.removeEventListener("message", onMessage);
  }, [config]);

  if (!config) return <SetupIssue issue={bootstrap.issue ?? "Configuration is missing."} />;
  return <WidgetCall config={config} panelState={panelState} />;
};
