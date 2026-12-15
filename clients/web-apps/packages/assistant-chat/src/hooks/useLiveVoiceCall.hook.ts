import type {
  VoiceAudioSource,
  VoiceCallSnapshot,
  VoiceSessionClient,
  VoiceSessionClientOptions,
  VoiceSessionMode,
  VoiceSessionRequest,
  VoiceSessionResponse,
  VoiceTurnLatencySample,
} from "@avplatform/voice-client";
import { toEndedVoiceCallSnapshot } from "@avplatform/voice-client/events";
import { createVoiceCallSnapshot, toErrorMessage } from "@avplatform/voice-client/snapshot";
import { useCallback, useEffect, useRef, useState } from "react";

import type { VoiceCallController } from "../types/voice-call.type";

type VoiceSessionClientConstructor = new (options: VoiceSessionClientOptions) => VoiceSessionClient;

export type UseLiveVoiceCallOptions = {
  flowVersionId: string;
  mode: VoiceSessionMode;
  prepare?: () => Promise<void>;
  createSession: (
    request: VoiceSessionRequest,
    signal: AbortSignal,
  ) => Promise<VoiceSessionResponse>;
  endSession?: (conversationId: string) => Promise<unknown>;
  /** Runs the browser latency meter and records each reply's figure as its turn's `heardMs`. */
  measureLatency?: boolean;
  onTurnLatency?: (sample: VoiceTurnLatencySample) => void;
};

/** Runs one live voice call and mirrors the shared client's snapshot into React state. */
export const useLiveVoiceCall = ({
  flowVersionId,
  mode,
  prepare,
  createSession,
  endSession,
  measureLatency,
  onTurnLatency,
}: UseLiveVoiceCallOptions): VoiceCallController => {
  const [snapshot, setSnapshot] = useState<VoiceCallSnapshot>(createVoiceCallSnapshot);
  const clientRef = useRef<VoiceSessionClient | null>(null);
  const createSessionRef = useRef(createSession);
  const prepareRef = useRef(prepare);
  const endSessionRef = useRef(endSession);
  const onTurnLatencyRef = useRef(onTurnLatency);
  const startGenerationRef = useRef(0);
  const isCallActiveRef = useRef(false);

  createSessionRef.current = createSession;
  prepareRef.current = prepare;
  endSessionRef.current = endSession;
  onTurnLatencyRef.current = onTurnLatency;

  const fail = useCallback((code: string, error: unknown, fallback: string) => {
    isCallActiveRef.current = false;
    setSnapshot((current) => ({
      ...current,
      state: "error",
      isActive: false,
      error: { code, message: toErrorMessage(error, fallback), retryable: true },
    }));
  }, []);

  const start = useCallback(() => {
    if (isCallActiveRef.current) return;
    isCallActiveRef.current = true;
    const generation = ++startGenerationRef.current;
    setSnapshot({ ...createVoiceCallSnapshot(), state: "connecting", isActive: true });

    void (async () => {
      const previousClient = clientRef.current;
      clientRef.current = null;
      // IMPORTANT NOTE: teardown starts synchronously and its microphone stop is
      // immediate; awaiting it would let one stalled leave block the next call.
      if (previousClient) void previousClient.dispose();

      let ClientConstructor: VoiceSessionClientConstructor;
      try {
        ({ VoiceSessionClient: ClientConstructor } =
          await import("@avplatform/voice-client/client"));
      } catch (error) {
        if (generation !== startGenerationRef.current) return;
        fail("client_unavailable", error, "The voice client could not be loaded.");
        return;
      }

      if (generation !== startGenerationRef.current) return;

      const client = new ClientConstructor({
        prepare: () => prepareRef.current?.() ?? Promise.resolve(),
        createSession: (request, signal) => createSessionRef.current(request, signal),
        endSession: (conversationId) =>
          endSessionRef.current?.(conversationId) ?? Promise.resolve(),
        measureLatency: measureLatency === true || onTurnLatencyRef.current !== undefined,
        onTurnLatency: (sample) => onTurnLatencyRef.current?.(sample),
        onSnapshot: (next) => {
          if (generation !== startGenerationRef.current) return;
          isCallActiveRef.current = next.isActive;
          setSnapshot(next);
        },
      });
      clientRef.current = client;

      try {
        await client.start({ flowVersionId, mode });
      } catch (error) {
        if (generation !== startGenerationRef.current) return;
        fail("session_failed", error, "The voice call could not be started.");
        if (clientRef.current === client) clientRef.current = null;
        await client.dispose();
      }
    })();
  }, [fail, flowVersionId, measureLatency, mode]);

  const end = useCallback(() => {
    // IMPORTANT NOTE: bumping the generation also cancels a start that is still
    // importing or saving the draft, so a ghost call cannot come online after end.
    startGenerationRef.current += 1;
    isCallActiveRef.current = false;
    const client = clientRef.current;
    clientRef.current = null;

    setSnapshot((current) => {
      const ended = toEndedVoiceCallSnapshot(current);
      return current.state === "error" ? { ...ended, state: "error" } : { ...ended, error: null };
    });

    if (!client) return;

    void (async () => {
      await client.end();
      await client.dispose();
    })();
  }, []);

  const toggleMute = useCallback(() => {
    void clientRef.current?.toggleMute();
  }, []);

  const resumeAudio = useCallback(() => {
    void clientRef.current?.resumeAudio();
  }, []);

  const readAudioBands = useCallback(
    (source: VoiceAudioSource, bandCount: number) =>
      clientRef.current?.readAudioBands(source, bandCount) ?? null,
    [],
  );

  useEffect(
    () => () => {
      startGenerationRef.current += 1;
      void clientRef.current?.dispose();
      clientRef.current = null;
    },
    [],
  );

  return { ...snapshot, start, end, toggleMute, resumeAudio, readAudioBands };
};
