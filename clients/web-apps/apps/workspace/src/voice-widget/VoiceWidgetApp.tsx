import {
  VOICE_CONSENT_LABELS,
  formatVoiceEscalationStatus,
  formatVoiceHandoverStatus,
  useLiveVoiceCall,
} from "@avplatform/assistant-chat/voice";
import type { VoiceCallState } from "@avplatform/voice-client";
import {
  BrainIcon,
  EarIcon,
  MicrophoneIcon,
  MicrophoneSlashIcon,
  PhoneDisconnectIcon,
  PhoneIcon,
  PhoneOutgoingIcon,
  SpeakerHighIcon,
  WarningIcon,
  WaveformIcon,
  XIcon,
} from "@phosphor-icons/react";
import { memo, useDeferredValue, useEffect, useRef, useState } from "react";

import { WidgetConversation } from "./WidgetConversation";
import { type WidgetConfig, closeWidget, readWidgetBootstrap } from "./widget-config.util";
import {
  type WidgetActivePhase,
  type WidgetOrbLook,
  getWidgetActivePhase,
  getWidgetEmptyHint,
  getWidgetOrbLook,
  getWidgetStatusLabel,
  getWidgetStatusTone,
} from "./widget-stage.util";

type WidgetPanelState = "idle" | "open" | "closed";

const formatCallTime = (ms: number) => {
  const totalSeconds = Math.floor(ms / 1000);
  return `${Math.floor(totalSeconds / 60)}:${String(totalSeconds % 60).padStart(2, "0")}`;
};

const CallTimer = memo(function CallTimer({ ms }: { ms: number }) {
  return <span className="vw-timer">{formatCallTime(ms)}</span>;
});

const ORB_BAR_SHAPES = ["vw-bar-1", "vw-bar-2", "vw-bar-3", "vw-bar-4", "vw-bar-5"];

const OrbMark = ({ look }: { look: WidgetOrbLook }) => {
  if (look === "speaking")
    return (
      <span className="vw-bars" aria-hidden="true">
        {ORB_BAR_SHAPES.map((shape) => (
          <span key={shape} className={`vw-bar ${shape}`} />
        ))}
      </span>
    );
  if (look === "thinking")
    return (
      <span className="vw-dots vw-dots-mark" aria-hidden="true">
        <span />
        <span />
        <span />
      </span>
    );

  switch (look) {
    case "connecting":
    case "transferred":
      return <PhoneOutgoingIcon aria-hidden="true" weight="duotone" className="vw-orb-icon" />;
    case "listening":
      return <MicrophoneIcon aria-hidden="true" weight="duotone" className="vw-orb-icon" />;
    case "muted":
      return <MicrophoneSlashIcon aria-hidden="true" weight="duotone" className="vw-orb-icon" />;
    case "ended":
      return <PhoneDisconnectIcon aria-hidden="true" weight="duotone" className="vw-orb-icon" />;
    case "error":
      return <WarningIcon aria-hidden="true" weight="duotone" className="vw-orb-icon" />;
    default:
      return <WaveformIcon aria-hidden="true" weight="duotone" className="vw-orb-icon" />;
  }
};

const WidgetOrb = memo(function WidgetOrb({
  state,
  isMuted,
  isActive,
  label,
}: {
  state: VoiceCallState;
  isMuted: boolean;
  isActive: boolean;
  label: string;
}) {
  const look = getWidgetOrbLook(state, isMuted, isActive);

  return (
    <div
      className="vw-orb"
      data-look={look}
      role="img"
      aria-label={look === "muted" ? "Microphone muted" : label}
    >
      <span className="vw-orb-aura" aria-hidden="true" />
      {look === "speaking" && (
        <>
          <span className="vw-orb-ripple" aria-hidden="true" />
          <span className="vw-orb-ripple vw-orb-ripple-delay" aria-hidden="true" />
        </>
      )}
      <span className="vw-orb-ring" aria-hidden="true" />
      {(look === "connecting" || look === "thinking") && (
        <span className="vw-orb-arc" aria-hidden="true" />
      )}
      <span className="vw-orb-core" aria-hidden="true" />
      <span className="vw-orb-mark">
        <OrbMark look={look} />
      </span>
    </div>
  );
});

const WIDGET_PHASES = [
  { key: "listening", label: "Listening", Icon: EarIcon },
  { key: "thinking", label: "Processing", Icon: BrainIcon },
  { key: "speaking", label: "Speaking", Icon: SpeakerHighIcon },
] as const;

const WidgetPhaseTrack = memo(function WidgetPhaseTrack({
  activePhase,
}: {
  activePhase: WidgetActivePhase;
}) {
  return (
    <div className="vw-phases" aria-hidden="true">
      {WIDGET_PHASES.map((phase, index) => (
        <span key={phase.key} className="vw-phase-wrap">
          {index > 0 && <span className="vw-phase-gap" aria-hidden="true" />}
          <span
            className="vw-phase"
            data-phase={phase.key}
            data-active={activePhase === phase.key ? "true" : "false"}
          >
            <span className="vw-phase-tile">
              <phase.Icon aria-hidden="true" />
            </span>
            <span className="vw-phase-label">{phase.label}</span>
          </span>
        </span>
      ))}
    </div>
  );
});

const WidgetCall = ({
  config,
  panelState,
}: {
  config: WidgetConfig;
  panelState: WidgetPanelState;
}) => {
  const call = useLiveVoiceCall({
    flowVersionId: "widget",
    mode: "live",
    createSession: (_request, signal) =>
      import("./widget-host-bridge.util").then((bridge) =>
        bridge.createWidgetVoiceSession(config.hostOrigin, signal),
      ),
    endSession: (conversationId) =>
      import("./widget-host-bridge.util").then((bridge) =>
        bridge.endWidgetVoiceSession(config.hostOrigin, conversationId),
      ),
  });
  const { start, end } = call;

  useEffect(() => {
    if (panelState === "closed" && call.isActive) end();
  }, [panelState, call.isActive, end]);

  const displayState = call.state;
  const statusLabel = getWidgetStatusLabel(
    displayState,
    call.isReconnecting,
    call.isMuted,
    call.isActive,
  );
  const statusTone = getWidgetStatusTone(
    displayState,
    call.isReconnecting,
    call.isMuted,
    call.isActive,
  );
  const activePhase = getWidgetActivePhase(
    displayState,
    call.isMuted,
    call.isActive,
    call.isReconnecting,
  );
  const audioConsent = call.consents.audio_recording;
  const isRecording = call.isActive && audioConsent?.decision === "granted";
  const deferredTurns = useDeferredValue(call.turns);
  const showPhaseTrack = call.isActive && displayState !== "transferred";

  const close = () => {
    if (call.isActive) end();
    // IMPORTANT NOTE: an embedded widget must let the host hide the popup, never blank
    // its own iframe; the host may reuse that iframe on the next open. A standalone
    // page has no host, so it keeps the ended state instead of blanking itself.
    if (window.parent === window) {
      window.close();
      return;
    }
    closeWidget(config.hostOrigin);
  };

  if (panelState === "closed") return null;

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
            {call.isActive && (
              <span
                className="vw-mic-chip"
                data-muted={call.isMuted ? "true" : undefined}
                aria-hidden="true"
              >
                <span className="vw-mic-dot" />
                {call.isMuted ? "Muted" : "Mic on"}
              </span>
            )}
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

      <section className="vw-stage" aria-label="Call status">
        <WidgetOrb
          state={displayState}
          isMuted={call.isMuted}
          isActive={call.isActive}
          label={statusLabel}
        />
        <p className="vw-stage-label" aria-hidden="true">
          {statusLabel}
        </p>
        {showPhaseTrack && <WidgetPhaseTrack activePhase={activePhase} />}
      </section>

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
          emptyHint={getWidgetEmptyHint(displayState, config.title)}
        />
      </main>

      <footer className="vw-dock">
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
  const [openKey, setOpenKey] = useState(0);
  const panelStateRef = useRef<WidgetPanelState>("idle");
  const config = bootstrap.config;

  useEffect(() => {
    const warm = () => {
      void import("@avplatform/voice-client/client");
      void import("./widget-host-bridge.util");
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
      if (event.data?.type === "avintra-voice-widget:open") {
        if (panelStateRef.current === "closed") setOpenKey((key) => key + 1);
        panelStateRef.current = "open";
        setPanelState("open");
      }
      if (event.data?.type === "avintra-voice-widget:hide") {
        panelStateRef.current = "closed";
        setPanelState("closed");
      }
    };
    window.addEventListener("message", onMessage);
    window.parent.postMessage({ type: "avintra-voice-widget:ready" }, config.hostOrigin);
    return () => window.removeEventListener("message", onMessage);
  }, [config]);

  if (!config) return <SetupIssue issue={bootstrap.issue ?? "Configuration is missing."} />;
  return <WidgetCall key={openKey} config={config} panelState={panelState} />;
};
