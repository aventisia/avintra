import { type AudioCaptureOptions, type RemoteTrack, Room, RoomEvent, Track } from "livekit-client";

import type {
  VoiceCallSnapshot,
  VoiceSessionError,
  VoiceSessionRequest,
  VoiceSessionResponse,
  VoiceTurnLatencySample,
} from "../types/voice-session.type";
import {
  MICROPHONE_LOST_ERROR,
  captureOptionsFor,
  checkMicrophoneAccess,
  toMicrophoneError,
} from "./voice-capture.util";
import {
  applyVoiceEvent,
  attachHeardMs,
  parseVoiceEvent,
  toEndedVoiceCallSnapshot,
} from "./voice-events";
import { VoiceTurnLatencyMeter } from "./voice-turn-latency.util";

const TIMER_INTERVAL_MS = 500;

// IMPORTANT NOTE: a worker that never joins leaves the caller in `connecting`
// with no feedback, so the client gives up on its own.
const SESSION_START_TIMEOUT_MS = 45_000;

// IMPORTANT NOTE: a half-open signaling socket can keep `disconnect()` waiting;
// the next call must not be blocked by a teardown that will never finish.
const ROOM_LEAVE_TIMEOUT_MS = 5_000;

// IMPORTANT NOTE: the browser can still play buffered agent audio after the worker reports `listening`.
const MIC_RESUME_DELAY_MS = 300;

const ignoreRejections = (promise: Promise<unknown>): Promise<void> =>
  promise.then(
    () => undefined,
    () => undefined,
  );

const withTimeout = async (promise: Promise<void>, timeoutMs: number): Promise<void> => {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<void>((resolve) => {
    timer = setTimeout(resolve, timeoutMs);
  });
  try {
    await Promise.race([promise, timeout]);
  } finally {
    if (timer !== undefined) clearTimeout(timer);
  }
};

export const toErrorMessage = (error: unknown, fallback: string): string => {
  if (typeof error === "string" && error.trim()) return error;
  if (error instanceof Error) {
    const data = (error as { response?: { data?: unknown } }).response?.data;
    if (typeof data === "string" && data.trim()) return data;
    if (error.message) return error.message;
  }
  return fallback;
};

export const createVoiceCallSnapshot = (): VoiceCallSnapshot => ({
  state: "idle",
  isActive: false,
  turns: [],
  callMs: 0,
  isMuted: false,
  error: null,
  conversationId: null,
  needsAudioResume: false,
  isReconnecting: false,
  consents: {},
  toolCallCueUrl: null,
});

export type VoiceSessionClientOptions = {
  prepare?: () => Promise<void>;
  createSession: (
    request: VoiceSessionRequest,
    signal: AbortSignal,
  ) => Promise<VoiceSessionResponse>;
  endSession?: (conversationId: string) => Promise<unknown>;
  onSnapshot: (snapshot: VoiceCallSnapshot) => void;
  /** Runs the browser latency meter; defaults to on when `onTurnLatency` is given. */
  measureLatency?: boolean;
  onTurnLatency?: (sample: VoiceTurnLatencySample) => void;
};

/**
 * Headless browser client for one voice session: joins the room, plays remote
 * audio, and turns worker events into snapshots. The host app supplies the
 * authenticated session bootstrap.
 */
export class VoiceSessionClient {
  private _snapshot = createVoiceCallSnapshot();
  private _room: Room | null = null;
  private _audioTracks = new Set<RemoteTrack>();
  private _timer: ReturnType<typeof setInterval> | null = null;
  private _micResumeTimer: ReturnType<typeof setTimeout> | null = null;
  private _micGated = false;
  private _micSyncRoom: Room | null = null;
  private _micSyncDone: Promise<void> = Promise.resolve();
  private _generation = 0;
  private _sessionAbort: AbortController | null = null;
  private _closedSessionId: string | null = null;
  private _startedAt = 0;
  private _workerStarted = false;
  private _captureOptions: AudioCaptureOptions = captureOptionsFor("none");
  private _latency: VoiceTurnLatencyMeter | null = null;
  private _pendingHeardMs: number | null = null;
  private _disposed = false;
  private readonly _prepare: VoiceSessionClientOptions["prepare"];
  private readonly _createSession: VoiceSessionClientOptions["createSession"];
  private readonly _endSession: VoiceSessionClientOptions["endSession"];
  private readonly _onSnapshot: VoiceSessionClientOptions["onSnapshot"];
  private readonly _onTurnLatency: VoiceSessionClientOptions["onTurnLatency"];
  private readonly _measureLatency: boolean;

  constructor(options: VoiceSessionClientOptions) {
    this._prepare = options.prepare;
    this._createSession = options.createSession;
    this._endSession = options.endSession;
    this._onSnapshot = options.onSnapshot;
    this._onTurnLatency = options.onTurnLatency;
    this._measureLatency = options.measureLatency ?? options.onTurnLatency !== undefined;
    if (typeof window !== "undefined") window.addEventListener("pagehide", this._handlePageHide);
  }

  async start(request: VoiceSessionRequest): Promise<void> {
    if (this._disposed) return;

    const generation = ++this._generation;
    this._abortSession();
    this._closeSession(this._snapshot.conversationId);
    await this._releaseRoom();
    if (generation !== this._generation) return;

    this._workerStarted = false;
    this._pendingHeardMs = null;
    this._setSnapshot({ ...createVoiceCallSnapshot(), state: "connecting", isActive: true });

    try {
      await this._prepare?.();
    } catch (error) {
      if (generation === this._generation) this._fail(error);
      return;
    }

    if (generation !== this._generation) return;

    const microphoneProblem = await checkMicrophoneAccess();
    if (generation !== this._generation) return;
    if (microphoneProblem) {
      this._failWith(microphoneProblem);
      return;
    }

    // IMPORTANT NOTE: the call clock starts once the draft is saved and the
    // microphone is usable, so it never covers the save or the permission prompt.
    this._startedAt = Date.now();
    this._startTimer();

    const abort = new AbortController();
    this._sessionAbort = abort;

    let session: VoiceSessionResponse;
    try {
      session = await this._createSession(request, abort.signal);
    } catch (error) {
      this._clearSessionAbort(abort);
      if (generation === this._generation) this._fail(error);
      return;
    }

    this._clearSessionAbort(abort);
    if (generation !== this._generation) {
      this._closeSession(session.conversationId);
      return;
    }
    if (!session.serverUrl || !session.clientToken || !session.conversationId) {
      this._closeSession(session.conversationId);
      this._fail(new Error("The voice session response is missing its room details."));
      return;
    }

    this._update({
      conversationId: session.conversationId,
      toolCallCueUrl: session.toolCallCueUrl || null,
    });
    this._captureOptions = captureOptionsFor(session.noiseCancellation ?? "none");
    this._latency = this._measureLatency
      ? new VoiceTurnLatencyMeter({
          conversationId: session.conversationId,
          onSample: (sample) => {
            this._pendingHeardMs = sample.t0ToT9Ms;
            this._attachPendingHeardMs();
            this._onTurnLatency?.(sample);
          },
        })
      : null;

    const room = new Room();
    this._room = room;
    this._bindRoom(room);

    try {
      await room.connect(session.serverUrl, session.clientToken);
    } catch (error) {
      if (this._room === room) this._room = null;
      await this._disconnectRoom(room);
      if (generation === this._generation) this._fail(error);
      else this._closeSession(session.conversationId);
      return;
    }

    if (generation !== this._generation) {
      if (this._room === room) this._room = null;
      this._closeSession(session.conversationId);
      await this._disconnectRoom(room);
      return;
    }

    this._attachExistingAudio(room);
    this._update({ needsAudioResume: !room.canPlaybackAudio });

    try {
      await this._syncMicrophone();
    } catch (error) {
      if (generation === this._generation) {
        this._failWith(toMicrophoneError(error));
        await this._releaseRoom();
      } else {
        this._closeSession(session.conversationId);
        await this._disconnectRoom(room);
      }
      return;
    }

    if (generation !== this._generation) {
      if (this._room === room) this._room = null;
      this._closeSession(session.conversationId);
      await this._disconnectRoom(room);
      return;
    }

    this._syncSpeechGate();
  }

  async end(): Promise<void> {
    if (this._disposed) return;
    ++this._generation;
    this._abortSession();
    // IMPORTANT NOTE: publish the terminal state before teardown so a slow leave
    // round-trip cannot leave the caller on a live-looking call screen.
    const ended = toEndedVoiceCallSnapshot(this._snapshot);
    this._setSnapshot(
      this._snapshot.state === "error" ? { ...ended, state: "error" } : { ...ended, error: null },
    );
    this._closeSession(this._snapshot.conversationId);
    await this._releaseRoom();
  }

  async toggleMute(): Promise<void> {
    if (!this._snapshot.isActive) return;

    const isMuted = !this._snapshot.isMuted;
    this._clearMicResumeTimer();
    this._micGated = !isMuted && this._snapshot.state === "speaking";
    this._update({ isMuted });

    try {
      await this._syncMicrophone();
    } catch (error) {
      if (this._snapshot.isActive) this._update({ isMuted: true, error: toMicrophoneError(error) });
    }
  }

  async resumeAudio(): Promise<void> {
    const room = this._room;
    if (!room) return;

    await room.startAudio();
    this._update({ needsAudioResume: !room.canPlaybackAudio });
  }

  async dispose(): Promise<void> {
    if (this._disposed) return;
    this._disposed = true;
    if (typeof window !== "undefined") {
      window.removeEventListener("pagehide", this._handlePageHide);
    }
    ++this._generation;
    this._abortSession();
    this._closeSession(this._snapshot.conversationId);
    await this._releaseRoom();
  }

  private _bindRoom(room: Room): void {
    room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
      if (this._room === room) this._attachAudio(track);
    });
    room.on(RoomEvent.TrackUnsubscribed, (track: RemoteTrack) => {
      if (this._room === room) this._detachAudio(track);
    });
    room.on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
      if (this._room === room) this._handleData(payload, topic);
    });
    room.on(RoomEvent.Disconnected, () => {
      if (this._room === room) this._handleDisconnected();
    });
    room.on(RoomEvent.AudioPlaybackStatusChanged, () => {
      if (this._room !== room) return;
      this._update({ needsAudioResume: this._snapshot.isActive && !room.canPlaybackAudio });
    });
    room.on(RoomEvent.Reconnecting, () => {
      if (this._room === room && this._snapshot.isActive) this._update({ isReconnecting: true });
    });
    room.on(RoomEvent.Reconnected, () => {
      if (this._room === room) this._update({ isReconnecting: false });
    });
    room.on(RoomEvent.TrackMuted, (publication, participant) => {
      if (this._room !== room || participant !== room.localParticipant) return;
      if (publication.source === Track.Source.Microphone) this._handleMicrophoneMuted(room);
    });
  }

  private readonly _handlePageHide = (): void => {
    if (this._snapshot.isActive) void this.end();
  };

  private _handleMicrophoneMuted(room: Room): void {
    // IMPORTANT NOTE: the client's own mute also raises this event, so only a
    // mute nobody asked for, outside a microphone change, means the mic was lost.
    if (this._micSyncRoom === room || !this._wantsMicrophone()) return;
    this._update({ isMuted: true, error: MICROPHONE_LOST_ERROR });
  }

  private _attachPendingHeardMs(): void {
    if (this._pendingHeardMs === null) return;
    const next = attachHeardMs(this._snapshot, this._pendingHeardMs);
    if (!next) return;
    this._pendingHeardMs = null;
    this._setSnapshot(next);
  }

  private _handleData(payload: Uint8Array, topic?: string): void {
    const event = parseVoiceEvent(payload, topic);
    if (!event) return;

    this._workerStarted = true;
    this._setSnapshot(applyVoiceEvent(this._snapshot, event));
    this._attachPendingHeardMs();
    if (event.type !== "session.closed") return;

    // IMPORTANT NOTE: a worker close can race the microphone publish, so cancel
    // the starting generation; otherwise the late publish leaves a live track.
    ++this._generation;
    this._abortSession();
    void this._releaseRoom();
  }

  private _handleDisconnected(): void {
    const wasActive = this._snapshot.isActive;
    ++this._generation;
    this._abortSession();
    this._closeSession(this._snapshot.conversationId);
    void this._releaseRoom();
    if (!wasActive) return;

    this._setSnapshot({
      ...toEndedVoiceCallSnapshot(this._snapshot),
      state: "error",
      error: {
        code: "disconnected",
        message:
          "The call lost its connection and could not reconnect. Check your network, then start the call again.",
        retryable: true,
      },
    });
  }

  private _attachExistingAudio(room: Room): void {
    for (const participant of room.remoteParticipants.values()) {
      for (const publication of participant.trackPublications.values()) {
        if (publication.track) this._attachAudio(publication.track);
      }
    }
  }

  private _attachAudio(track: RemoteTrack): void {
    if (track.kind !== Track.Kind.Audio || this._audioTracks.has(track)) return;
    if (typeof document === "undefined") return;

    const element = track.attach();
    element.autoplay = true;
    element.style.display = "none";
    document.body.appendChild(element);
    this._audioTracks.add(track);
    const mediaStreamTrack = track.mediaStreamTrack;
    if (mediaStreamTrack) this._latency?.attachAgent(mediaStreamTrack);
  }

  private _detachAudio(track: RemoteTrack): void {
    if (!this._audioTracks.delete(track)) return;
    const mediaStreamTrack = track.mediaStreamTrack;
    if (mediaStreamTrack) this._latency?.detachAgent(mediaStreamTrack);
    track.detach().forEach((element) => element.remove());
  }

  private _detachAudioTracks(): void {
    for (const track of this._audioTracks.values()) {
      track.detach().forEach((element) => element.remove());
    }
    this._audioTracks.clear();
  }

  private async _releaseRoom(): Promise<void> {
    const room = this._room;
    this._room = null;
    this._stopTimer();
    this._clearMicResumeTimer();
    this._micGated = false;
    this._micSyncRoom = null;
    this._micSyncDone = Promise.resolve();
    this._detachAudioTracks();
    this._latency?.dispose();
    this._latency = null;

    if (!room) return;

    await this._disconnectRoom(room);
  }

  private async _disconnectRoom(room: Room): Promise<void> {
    // IMPORTANT NOTE: `disconnect()` waits for the leave round-trip before it
    // stops capture, so stop the microphone first; a dead socket must not keep
    // the caller audible or the next call blocked.
    room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track?.stop();
    await withTimeout(ignoreRejections(room.disconnect()), ROOM_LEAVE_TIMEOUT_MS);
    // IMPORTANT NOTE: `disconnect()` skips its own `engine.close()` when the leave
    // request fails, so a timed-out leave would keep this room joined on the
    // server and the next calls would pile up behind the per-user session cap.
    if (room.engine) await ignoreRejections(room.engine.close());
  }

  private _abortSession(): void {
    this._sessionAbort?.abort();
    this._sessionAbort = null;
  }

  private _clearSessionAbort(abort: AbortController): void {
    if (this._sessionAbort === abort) this._sessionAbort = null;
  }

  private _startTimer(): void {
    this._stopTimer();
    this._timer = setInterval(() => {
      if (!this._snapshot.isActive) return;

      const elapsed = Date.now() - this._startedAt;
      this._update({ callMs: elapsed });

      if (
        !this._workerStarted &&
        this._snapshot.state === "connecting" &&
        elapsed >= SESSION_START_TIMEOUT_MS
      ) {
        ++this._generation;
        this._abortSession();
        this._fail(new Error("The voice session did not start."));
        void this._releaseRoom();
      }
    }, TIMER_INTERVAL_MS);
  }

  private _stopTimer(): void {
    if (this._timer === null) return;
    clearInterval(this._timer);
    this._timer = null;
  }

  private _fail(error: unknown): void {
    this._failWith({
      code: "session_failed",
      message: toErrorMessage(error, "The voice call could not be started."),
      retryable: true,
    });
  }

  private _failWith(error: VoiceSessionError): void {
    this._closeSession(this._snapshot.conversationId);
    this._stopTimer();
    this._setSnapshot({ ...toEndedVoiceCallSnapshot(this._snapshot), state: "error", error });
  }

  private _closeSession(conversationId: string | null): void {
    if (!conversationId || this._closedSessionId === conversationId) return;
    this._closedSessionId = conversationId;
    // IMPORTANT NOTE: the browser also ends the backend row, so a worker that
    // never got a job can not keep the session counted against the per-user cap.
    void ignoreRejections(this._endSession?.(conversationId) ?? Promise.resolve());
  }

  private _update(patch: Partial<VoiceCallSnapshot>): void {
    this._setSnapshot({ ...this._snapshot, ...patch });
  }

  private _setSnapshot(snapshot: VoiceCallSnapshot): void {
    const previousState = this._snapshot.state;
    this._snapshot = snapshot;
    if (!this._disposed) this._onSnapshot(this._snapshot);
    if (previousState !== this._snapshot.state) this._syncSpeechGate();
  }

  private _syncSpeechGate(): void {
    this._clearMicResumeTimer();

    if (this._snapshot.state === "speaking") {
      if (this._micGated || !this._wantsMicrophone()) return;
      this._micGated = true;
      void ignoreRejections(this._syncMicrophone());
      return;
    }

    if (!this._micGated) return;

    if (!this._snapshot.isActive || this._snapshot.isMuted) {
      this._micGated = false;
      return;
    }

    this._micResumeTimer = setTimeout(() => {
      this._micResumeTimer = null;
      this._micGated = false;
      void ignoreRejections(this._syncMicrophone());
    }, MIC_RESUME_DELAY_MS);
  }

  private _wantsMicrophone(): boolean {
    return this._snapshot.isActive && !this._snapshot.isMuted && !this._micGated;
  }

  // IMPORTANT NOTE: LiveKit reports the microphone off until a publish settles,
  // so changes are serialised per room and re-checked against the wanted state
  // after each step; otherwise a quick mute during a publish leaves the mic live.
  private _syncMicrophone(): Promise<void> {
    const room = this._room;
    if (!room) return Promise.resolve();
    if (this._micSyncRoom !== room) this._micSyncDone = this._reconcileMicrophone(room);
    return this._micSyncDone;
  }

  private async _reconcileMicrophone(room: Room): Promise<void> {
    this._micSyncRoom = room;
    let applied: boolean | null = null;
    try {
      while (this._room === room) {
        const wanted = this._wantsMicrophone();
        if (wanted === room.localParticipant.isMicrophoneEnabled || wanted === applied) return;
        applied = wanted;
        await room.localParticipant.setMicrophoneEnabled(wanted, this._captureOptions);
        const track = wanted ? this._micTrack() : undefined;
        if (track) this._latency?.attachMicrophone(track);
      }
    } finally {
      if (this._micSyncRoom === room) this._micSyncRoom = null;
    }
  }

  private _micTrack(): MediaStreamTrack | undefined {
    return this._room?.localParticipant.getTrackPublication(Track.Source.Microphone)?.track
      ?.mediaStreamTrack;
  }

  private _clearMicResumeTimer(): void {
    if (this._micResumeTimer === null) return;
    clearTimeout(this._micResumeTimer);
    this._micResumeTimer = null;
  }
}
