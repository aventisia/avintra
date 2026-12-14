import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { VoiceCallSnapshot, VoiceSessionResponse } from "../types/voice-session.type";
import { VoiceSessionClient } from "./voice-session-client";

const { FakeRoom, fakeRooms, connectControl, meters } = vi.hoisted(() => {
  type Listener = (...args: unknown[]) => void;
  type FakeMicrophoneTrack = { stop: () => void };

  class FakeRoom {
    readonly listeners = new Map<string, Listener[]>();
    readonly remoteParticipants = new Map<string, unknown>();
    disconnected = false;
    readonly localParticipant = {
      isMicrophoneEnabled: false,
      microphoneTrack: null as FakeMicrophoneTrack | null,
      setMicrophoneEnabled: vi.fn(async (enabled: boolean) => {
        if (!enabled && this.localParticipant.isMicrophoneEnabled) {
          this.emit("trackMuted", { source: "microphone" }, this.localParticipant);
        }
        this.localParticipant.isMicrophoneEnabled = enabled;
        if (enabled && !this.localParticipant.microphoneTrack) {
          this.localParticipant.microphoneTrack = { stop: vi.fn() };
        }
      }),
      getTrackPublication: vi.fn((source: string) =>
        source === "microphone" && this.localParticipant.microphoneTrack
          ? { track: this.localParticipant.microphoneTrack }
          : undefined,
      ),
    };
    canPlaybackAudio = true;
    readonly connect = vi.fn(() => connectControl.promise ?? Promise.resolve());
    readonly disconnect = vi.fn(async () => {
      this.disconnected = true;
      this.localParticipant.isMicrophoneEnabled = false;
      this.engine = undefined;
    });
    engine: { close: ReturnType<typeof vi.fn> } | undefined = {
      close: vi.fn(async () => {
        this.disconnected = true;
      }),
    };
    readonly startAudio = vi.fn(async () => undefined);

    on(event: string, listener: Listener): this {
      this.listeners.set(event, [...(this.listeners.get(event) ?? []), listener]);
      return this;
    }

    emit(event: string, ...args: unknown[]): void {
      for (const listener of this.listeners.get(event) ?? []) listener(...args);
    }
  }

  return {
    FakeRoom,
    fakeRooms: [] as FakeRoom[],
    connectControl: { promise: null as Promise<void> | null },
    meters: [] as { onSample: (sample: Record<string, unknown>) => void }[],
  };
});

vi.mock("./voice-turn-latency.util", () => ({
  VoiceTurnLatencyMeter: class {
    constructor(options: { onSample: (sample: Record<string, unknown>) => void }) {
      meters.push(options);
    }
    attachMicrophone(): void {}
    attachAgent(): void {}
    detachAgent(): void {}
    dispose(): void {}
  },
}));

vi.mock("livekit-client", () => ({
  Room: class extends FakeRoom {
    constructor() {
      super();
      fakeRooms.push(this);
    }
  },
  RoomEvent: {
    TrackSubscribed: "trackSubscribed",
    TrackUnsubscribed: "trackUnsubscribed",
    DataReceived: "dataReceived",
    Disconnected: "disconnected",
    AudioPlaybackStatusChanged: "audioPlaybackStatusChanged",
    Reconnecting: "reconnecting",
    Reconnected: "reconnected",
    TrackMuted: "trackMuted",
  },
  Track: { Kind: { Audio: "audio" }, Source: { Microphone: "microphone" } },
}));

const SESSION = {
  roomName: "room",
  serverUrl: "ws://localhost:7880",
  clientToken: "token",
  expiresIn: 60,
  conversationId: "conversation-1",
  agentName: "voice-agent",
  mode: "test",
  noiseCancellation: "auto",
} as const;

const START_TIMEOUT_MS = 45_000;
const ROOM_LEAVE_TIMEOUT_MS = 5_000;

const emitState = (room: (typeof fakeRooms)[number], state: string): void => {
  const event = new TextEncoder().encode(
    JSON.stringify({ type: "session.state", conversationId: SESSION.conversationId, state }),
  );
  room.emit("dataReceived", event, undefined, undefined, "avintra.voice");
};

const emitData = (room: (typeof fakeRooms)[number], payload: Record<string, unknown>): void => {
  const event = new TextEncoder().encode(
    JSON.stringify({ conversationId: SESSION.conversationId, ...payload }),
  );
  room.emit("dataReceived", event, undefined, undefined, "avintra.voice");
};

const startCall = async () => {
  const client = new VoiceSessionClient({
    createSession: async () => ({ ...SESSION }),
    onSnapshot: () => undefined,
  });
  await client.start({ flowVersionId: "version-1", mode: "test" });
  return { client, room: fakeRooms[0] };
};

const getUserMedia = vi.fn(async () => ({ getTracks: () => [{ stop: () => undefined }] }));

const domError = (name: string) => Object.assign(new Error(name), { name });

beforeEach(() => {
  vi.useFakeTimers();
  fakeRooms.length = 0;
  meters.length = 0;
  connectControl.promise = null;
  getUserMedia.mockClear();
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("VoiceSessionClient turn times", () => {
  it("shows the worker's timestamp for each turn as it arrives", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });
    await client.start({ flowVersionId: "version-1", mode: "test" });
    const room = fakeRooms[0];
    const at = (seconds: number) => new Date(seconds * 1000).toISOString();

    emitData(room, {
      type: "transcript.interim",
      role: "user",
      text: "bo",
      timestamp: 1_700_000_001,
    });
    const interimTime = snapshots.at(-1)?.turns[0]?.createdAt;
    expect(interimTime).toBe(at(1_700_000_001));

    emitData(room, {
      type: "transcript.interim",
      role: "user",
      text: "book",
      timestamp: 1_700_000_002,
    });
    expect(snapshots.at(-1)?.turns[0]?.createdAt).toBe(interimTime);

    emitData(room, {
      type: "transcript.final",
      role: "user",
      text: "book",
      timestamp: 1_700_000_003,
    });
    expect(snapshots.at(-1)?.turns[0]?.createdAt).toBe(interimTime);

    emitData(room, {
      type: "tool.call",
      tool: { name: "search" },
      turnId: 1,
      timestamp: 1_700_000_004,
    });
    expect(snapshots.at(-1)?.turns[1]?.createdAt).toBe(at(1_700_000_004));

    emitData(room, { type: "transcript.final", role: "assistant", text: "no time", turnId: 2 });
    expect(snapshots.at(-1)?.turns[2]?.createdAt).toBeUndefined();

    await client.end();
  });
});

describe("VoiceSessionClient agent identity", () => {
  it("starts on the primary agent and follows agent.state handovers", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const primary = {
      id: "flow-primary",
      name: "Support Agent",
      versionId: "version-primary",
      role: "primary" as const,
      depth: 0,
    };
    const manager = {
      id: "flow-manager",
      name: "Billing Manager",
      versionId: "version-manager",
      role: "manager" as const,
      depth: 1,
    };
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION, agent: primary }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });
    await client.start({ flowVersionId: "version-1", mode: "test" });

    expect(snapshots.at(-1)?.activeAgent).toEqual(primary);

    emitData(fakeRooms[0], { type: "agent.state", agent: manager, reason: "handover" });
    expect(snapshots.at(-1)?.activeAgent).toEqual(manager);

    emitData(fakeRooms[0], { type: "agent.state", agent: primary, reason: "session_start" });
    expect(snapshots.at(-1)?.activeAgent).toEqual(primary);

    await client.end();
  });
});

describe("VoiceSessionClient call timer", () => {
  it("starts counting when connecting begins, after the draft save", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    let finishPrepare = () => {};
    const client = new VoiceSessionClient({
      prepare: () =>
        new Promise((resolve) => {
          finishPrepare = () => resolve();
        }),
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    const starting = client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(5_000);
    expect(snapshots.at(-1)?.callMs).toBe(0);

    finishPrepare();
    await starting;
    await vi.advanceTimersByTimeAsync(5_000);
    expect(snapshots.at(-1)?.callMs).toBe(5_000);

    emitState(fakeRooms[0], "listening");
    await vi.advanceTimersByTimeAsync(1_000);
    expect(snapshots.at(-1)?.callMs).toBe(6_000);

    await client.end();
  });

  it("keeps the timer at zero when the call is rejected before it goes live", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    await client.start({ flowVersionId: "version-1", mode: "test" });
    emitData(fakeRooms[0], { type: "session.closed", code: 4000 });
    await vi.advanceTimersByTimeAsync(2_000);

    expect(snapshots.at(-1)?.state).toBe("error");
    expect(snapshots.at(-1)?.callMs).toBe(0);

    await client.end();
  });
});

describe("VoiceSessionClient start timeout", () => {
  it("fails a call that never reaches the worker", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: () => new Promise(() => {}),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    void client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(START_TIMEOUT_MS);

    expect(snapshots.at(-1)?.state).toBe("error");
    expect(snapshots.at(-1)?.isActive).toBe(false);
    expect(snapshots.at(-1)?.error?.message).toBe("The voice session did not start.");
  });

  it("ignores a session that arrives after the start timeout", async () => {
    let resolveSession: (session: VoiceSessionResponse) => void = () => {};
    const client = new VoiceSessionClient({
      createSession: () =>
        new Promise<VoiceSessionResponse>((resolve) => {
          resolveSession = resolve;
        }),
      onSnapshot: () => undefined,
    });

    void client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(START_TIMEOUT_MS);
    resolveSession({ ...SESSION });
    await vi.advanceTimersByTimeAsync(0);

    expect(fakeRooms).toHaveLength(0);
  });

  it("keeps a call that reached the worker before the deadline", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    await client.start({ flowVersionId: "version-1", mode: "test" });
    emitState(fakeRooms[0], "listening");
    await vi.advanceTimersByTimeAsync(START_TIMEOUT_MS);

    expect(snapshots.at(-1)?.state).toBe("listening");
    expect(snapshots.at(-1)?.isActive).toBe(true);

    await client.end();
  });
});

describe("VoiceSessionClient lifecycle races", () => {
  it("aborts the pending session request when the call ends", async () => {
    let signal: AbortSignal | undefined;
    let finishSession: (session: VoiceSessionResponse) => void = () => {};
    const client = new VoiceSessionClient({
      createSession: (_request, requestSignal) => {
        signal = requestSignal;
        return new Promise((resolve) => {
          finishSession = resolve;
        });
      },
      onSnapshot: () => undefined,
    });

    void client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(0);

    expect(signal).toBeDefined();
    const ending = client.end();
    expect(signal?.aborted).toBe(true);

    finishSession({ ...SESSION });
    await ending;
    await vi.advanceTimersByTimeAsync(0);

    expect(fakeRooms).toHaveLength(0);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("ends the backend session when the caller hangs up", async () => {
    const endSession = vi.fn(async () => undefined);
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      endSession,
      onSnapshot: () => undefined,
    });

    await client.start({ flowVersionId: "version-1", mode: "test" });
    await client.end();
    await client.dispose();

    expect(endSession).toHaveBeenCalledTimes(1);
    expect(endSession).toHaveBeenCalledWith(SESSION.conversationId);
  });

  it("ends the previous backend session when a new call starts", async () => {
    const endSession = vi.fn(async () => undefined);
    let created = 0;
    const client = new VoiceSessionClient({
      createSession: async () => ({
        ...SESSION,
        conversationId: `conversation-${++created}`,
      }),
      endSession,
      onSnapshot: () => undefined,
    });

    await client.start({ flowVersionId: "version-1", mode: "test" });
    await client.start({ flowVersionId: "version-1", mode: "test" });

    expect(endSession).toHaveBeenCalledWith("conversation-1");
  });

  it("ends the backend session when the start times out", async () => {
    const endSession = vi.fn(async () => undefined);
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      endSession,
      onSnapshot: () => undefined,
    });

    await client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(START_TIMEOUT_MS);

    expect(endSession).toHaveBeenCalledWith(SESSION.conversationId);

    await client.end();
    expect(endSession).toHaveBeenCalledTimes(1);
  });

  it("does not start a call when end arrives during the draft save", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    let startedPrepare = false;
    let finishPrepare: () => void = () => {};
    const client = new VoiceSessionClient({
      prepare: () => {
        startedPrepare = true;
        return new Promise((resolve) => {
          finishPrepare = resolve;
        });
      },
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    const starting = client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(0);
    expect(startedPrepare).toBe(true);

    const ending = client.end();
    finishPrepare();
    await Promise.all([starting, ending]);

    expect(fakeRooms).toHaveLength(0);
    expect(snapshots.at(-1)?.state).toBe("ended");
    expect(snapshots.at(-1)?.isActive).toBe(false);
  });

  it("stops a microphone track published after the call ended", async () => {
    let finishConnect: () => void = () => {};
    connectControl.promise = new Promise<void>((resolve) => {
      finishConnect = resolve;
    });

    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: () => undefined,
    });

    const starting = client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(0);

    const room = fakeRooms[0];
    let finishPublish: () => void = () => {};
    room.localParticipant.setMicrophoneEnabled = vi.fn(async (enabled: boolean) => {
      if (!enabled) return;
      await new Promise<void>((resolve) => {
        finishPublish = resolve;
      });
      room.localParticipant.microphoneTrack = { stop: vi.fn() };
      room.localParticipant.isMicrophoneEnabled = true;
    });

    finishConnect();
    await vi.advanceTimersByTimeAsync(0);
    expect(room.localParticipant.setMicrophoneEnabled).toHaveBeenCalledWith(
      true,
      expect.anything(),
    );

    await client.end();
    expect(room.disconnected).toBe(true);

    finishPublish();
    await starting;

    expect(room.localParticipant.microphoneTrack?.stop).toHaveBeenCalled();
  });

  it("stops a microphone track published after the worker closed the call", async () => {
    let finishConnect: () => void = () => {};
    connectControl.promise = new Promise<void>((resolve) => {
      finishConnect = resolve;
    });

    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    const starting = client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(0);

    const room = fakeRooms[0];
    let finishPublish: () => void = () => {};
    room.localParticipant.setMicrophoneEnabled = vi.fn(async (enabled: boolean) => {
      if (!enabled) return;
      await new Promise<void>((resolve) => {
        finishPublish = resolve;
      });
      room.localParticipant.microphoneTrack = { stop: vi.fn() };
      room.localParticipant.isMicrophoneEnabled = true;
    });

    finishConnect();
    await vi.advanceTimersByTimeAsync(0);
    emitData(room, { type: "session.closed", code: 1000 });
    await vi.advanceTimersByTimeAsync(0);

    expect(snapshots.at(-1)?.state).toBe("ended");
    expect(room.disconnected).toBe(true);

    finishPublish();
    await starting;

    expect(room.localParticipant.microphoneTrack?.stop).toHaveBeenCalled();
  });

  it("does not let a stalled leave block the next call", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    await client.start({ flowVersionId: "version-1", mode: "test" });
    const first = fakeRooms[0];
    const firstEngine = first.engine;
    first.disconnect.mockImplementation(() => new Promise<void>(() => {}));

    const ending = client.end();
    const starting = client.start({ flowVersionId: "version-1", mode: "test" });
    await starting;

    expect(fakeRooms).toHaveLength(2);
    const second = fakeRooms[1];
    emitState(second, "listening");
    expect(snapshots.at(-1)?.state).toBe("listening");

    await client.end();
    await vi.advanceTimersByTimeAsync(ROOM_LEAVE_TIMEOUT_MS);
    await ending;

    expect(first.disconnect).toHaveBeenCalled();
    expect(firstEngine?.close).toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("runs rapid overlapping start/end cycles without leftover rooms or timers", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    await client.start({ flowVersionId: "version-1", mode: "test" });

    for (let cycle = 0; cycle < 12; cycle += 1) {
      const room = fakeRooms.at(-1);
      if (!room) throw new Error("cycle did not create a room");

      emitState(room, "listening");
      emitState(room, "speaking");

      const ending = client.end();
      const starting = client.start({ flowVersionId: "version-1", mode: "test" });
      await Promise.all([ending, starting]);
    }
    await client.end();

    expect(fakeRooms).toHaveLength(13);
    for (const room of fakeRooms) {
      expect(room.disconnect).toHaveBeenCalled();
      expect(room.localParticipant.microphoneTrack?.stop).toHaveBeenCalled();
    }
    expect(snapshots.at(-1)?.state).toBe("ended");
    expect(snapshots.at(-1)?.isActive).toBe(false);
    expect(vi.getTimerCount()).toBe(0);

    const emitted = snapshots.length;
    await vi.advanceTimersByTimeAsync(ROOM_LEAVE_TIMEOUT_MS);
    expect(snapshots.length).toBe(emitted);
  });
});

describe("VoiceSessionClient barge-in", () => {
  it("keeps the microphone on while the agent speaks", async () => {
    const { client, room } = await startCall();
    expect(room.localParticipant.isMicrophoneEnabled).toBe(true);

    emitState(room, "speaking");
    expect(room.localParticipant.isMicrophoneEnabled).toBe(true);

    emitState(room, "listening");
    expect(room.localParticipant.isMicrophoneEnabled).toBe(true);

    await client.end();
  });

  it("keeps a manual mute across an agent turn", async () => {
    const { client, room } = await startCall();
    await client.toggleMute();
    expect(room.localParticipant.isMicrophoneEnabled).toBe(false);

    emitState(room, "speaking");
    emitState(room, "listening");
    emitState(room, "speaking");
    expect(room.localParticipant.isMicrophoneEnabled).toBe(false);

    await client.toggleMute();
    expect(room.localParticipant.isMicrophoneEnabled).toBe(true);

    await client.end();
  });
});

describe("VoiceSessionClient mute", () => {
  it("keeps the microphone off when the caller mutes while connecting", async () => {
    let finishConnect: () => void = () => {};
    connectControl.promise = new Promise<void>((resolve) => {
      finishConnect = resolve;
    });
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    const starting = client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(0);
    await client.toggleMute();
    expect(snapshots.at(-1)?.isMuted).toBe(true);

    finishConnect();
    await starting;

    expect(fakeRooms[0].localParticipant.isMicrophoneEnabled).toBe(false);
    expect(snapshots.at(-1)?.isMuted).toBe(true);

    await client.toggleMute();
    expect(fakeRooms[0].localParticipant.isMicrophoneEnabled).toBe(true);

    await client.end();
  });

  it("matches the microphone to the last click after quick repeated toggles", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });
    await client.start({ flowVersionId: "version-1", mode: "test" });
    const room = fakeRooms[0];
    emitState(room, "listening");
    room.localParticipant.setMicrophoneEnabled = vi.fn(async (enabled: boolean) => {
      await new Promise((resolve) => setTimeout(resolve, 50));
      room.localParticipant.isMicrophoneEnabled = enabled;
    });

    void client.toggleMute();
    void client.toggleMute();
    await vi.advanceTimersByTimeAsync(200);

    expect(snapshots.at(-1)?.isMuted).toBe(false);
    expect(room.localParticipant.isMicrophoneEnabled).toBe(true);

    void client.toggleMute();
    void client.toggleMute();
    void client.toggleMute();
    await vi.advanceTimersByTimeAsync(200);

    expect(snapshots.at(-1)?.isMuted).toBe(true);
    expect(room.localParticipant.isMicrophoneEnabled).toBe(false);

    await client.end();
  });
});

describe("VoiceSessionClient feedback", () => {
  it("shows connecting as soon as the call starts, during the draft save", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      prepare: () => new Promise(() => {}),
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    void client.start({ flowVersionId: "version-1", mode: "test" });
    await vi.advanceTimersByTimeAsync(0);

    expect(snapshots.at(-1)).toMatchObject({ state: "connecting", isActive: true, callMs: 0 });

    await client.end();
  });

  it("checks the microphone before creating a session", async () => {
    getUserMedia.mockRejectedValueOnce(domError("NotFoundError"));
    const createSession = vi.fn(async () => ({ ...SESSION }));
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession,
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });

    await client.start({ flowVersionId: "version-1", mode: "test" });

    expect(createSession).not.toHaveBeenCalled();
    expect(snapshots.at(-1)).toMatchObject({ state: "error", isActive: false });
    expect(snapshots.at(-1)?.error?.code).toBe("microphone_not_found");
  });

  it("shows a microphone lost mid-call as muted with an error", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });
    await client.start({ flowVersionId: "version-1", mode: "test" });
    const room = fakeRooms[0];
    expect(snapshots.at(-1)?.error).toBeNull();

    room.localParticipant.isMicrophoneEnabled = false;
    room.emit("trackMuted", { source: "microphone" }, room.localParticipant);

    expect(snapshots.at(-1)?.isMuted).toBe(true);
    expect(snapshots.at(-1)?.isActive).toBe(true);
    expect(snapshots.at(-1)?.error?.code).toBe("microphone_lost");

    await client.end();
  });

  it("shows reconnecting while the room recovers", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });
    await client.start({ flowVersionId: "version-1", mode: "test" });
    const room = fakeRooms[0];

    room.emit("reconnecting");
    expect(snapshots.at(-1)?.isReconnecting).toBe(true);

    room.emit("reconnected");
    expect(snapshots.at(-1)?.isReconnecting).toBe(false);

    await client.end();
  });

  it("ends the session when the page is closed", async () => {
    vi.stubGlobal("window", new EventTarget());
    const endSession = vi.fn(async () => undefined);
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      endSession,
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });
    await client.start({ flowVersionId: "version-1", mode: "test" });

    window.dispatchEvent(new Event("pagehide"));

    expect(endSession).toHaveBeenCalledWith(SESSION.conversationId);
    expect(snapshots.at(-1)?.state).toBe("ended");

    await client.dispose();
  });
});

describe("VoiceSessionClient browser latency", () => {
  it("records the browser-measured wait on the reply it measured", async () => {
    const snapshots: VoiceCallSnapshot[] = [];
    const client = new VoiceSessionClient({
      createSession: async () => ({ ...SESSION }),
      measureLatency: true,
      onSnapshot: (snapshot) => snapshots.push(snapshot),
    });
    await client.start({ flowVersionId: "version-1", mode: "test" });
    const room = fakeRooms.at(-1)!;

    emitData(room, { type: "transcript.final", role: "user", text: "hi" });
    meters.at(-1)!.onSample({
      conversationId: SESSION.conversationId,
      t0ToT9Ms: 640,
      t0At: "",
      t9At: "",
    });
    emitData(room, { type: "transcript.final", role: "assistant", text: "Hello", turnId: 1 });
    expect(snapshots.at(-1)?.turns.at(-1)).toMatchObject({ speaker: "agent", heardMs: 640 });

    emitData(room, { type: "transcript.final", role: "user", text: "and then" });
    emitData(room, { type: "transcript.final", role: "assistant", text: "Sure", turnId: 2 });
    expect(snapshots.at(-1)?.turns.at(-1)?.heardMs).toBeUndefined();

    await client.end();
  });

  it("does not measure latency unless asked", async () => {
    const { client } = await startCall();

    expect(meters).toHaveLength(0);

    await client.end();
  });
});
