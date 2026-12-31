import { describe, expect, it } from "vitest";

import type {
  VoiceCallSnapshot,
  VoiceServerEvent,
  VoiceTurnTiming,
} from "../types/voice-session.type";
import {
  VOICE_EVENT_TOPIC,
  applyVoiceEvent,
  attachHeardMs,
  parseVoiceEvent,
  toEndedVoiceCallSnapshot,
} from "./voice-events";

const CONVERSATION_ID = "conversation-1";

const encode = (payload: unknown): Uint8Array => new TextEncoder().encode(JSON.stringify(payload));

const parse = (payload: unknown, topic?: string): VoiceServerEvent | null =>
  parseVoiceEvent(encode(payload), topic);

const basePayload = { conversationId: CONVERSATION_ID, timestamp: 1 };

const createSnapshot = (patch: Partial<VoiceCallSnapshot> = {}): VoiceCallSnapshot => ({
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
  ambienceUrl: null,
  escalation: null,
  activeAgent: null,
  handover: null,
  connectionTiming: null,
  noiseFilterStatus: null,
  sessionDurationMs: null,
  ...patch,
});

const activeSnapshot = (patch: Partial<VoiceCallSnapshot> = {}): VoiceCallSnapshot =>
  createSnapshot({ state: "listening", isActive: true, conversationId: CONVERSATION_ID, ...patch });

const turnTiming = (patch: Partial<VoiceTurnTiming> = {}): VoiceTurnTiming => ({
  sttMs: 300,
  llmFirstTokenMs: 500,
  ttsFirstAudioMs: 800,
  turnTotalMs: 1200,
  endpointingMs: 250,
  callerToSpeakingMs: 1350,
  ttftMs: null,
  durationMs: null,
  ...patch,
});

describe("parseVoiceEvent", () => {
  it("decodes every contract event type", () => {
    expect(
      parse({ ...basePayload, type: "session.state", state: "speaking", previousState: "idle" }),
    ).toEqual({
      type: "session.state",
      conversationId: CONVERSATION_ID,
      state: "speaking",
      previousState: "idle",
    });

    expect(
      parse({ ...basePayload, type: "transcript.final", role: "assistant", text: "hi", turnId: 2 }),
    ).toEqual({
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "hi",
      turnId: 2,
      timestamp: 1,
    });

    expect(
      parse({ ...basePayload, type: "transcript.interim", role: "user", text: "hel" }),
    ).toEqual({
      type: "transcript.interim",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "hel",
      timestamp: 1,
    });

    expect(
      parse({
        ...basePayload,
        type: "consent.state",
        purpose: "audio_recording",
        decision: "granted",
        method: "voice",
      }),
    ).toEqual({
      type: "consent.state",
      conversationId: CONVERSATION_ID,
      purpose: "audio_recording",
      decision: "granted",
      method: "voice",
      timestamp: 1,
    });

    expect(
      parse({
        ...basePayload,
        type: "escalation.dialing",
        ruleId: "rule-1",
        destinationType: "phone",
        label: "Billing",
        fallback: false,
        reason: "Caller asked for a person",
      }),
    ).toEqual({
      type: "escalation.dialing",
      conversationId: CONVERSATION_ID,
      ruleId: "rule-1",
      destinationType: "phone",
      label: "Billing",
      fallback: false,
      reason: "Caller asked for a person",
      timestamp: 1,
    });

    expect(
      parse({
        ...basePayload,
        type: "escalation.simulated",
        ruleId: "rule-2",
        destinationType: "sip",
        label: "Support",
        fallbackChain: ["sip", "phone", "reprompt"],
      }),
    ).toEqual({
      type: "escalation.simulated",
      conversationId: CONVERSATION_ID,
      ruleId: "rule-2",
      destinationType: "sip",
      label: "Support",
      fallbackChain: ["sip", "phone", "reprompt"],
      timestamp: 1,
    });

    expect(
      parse({
        ...basePayload,
        type: "escalation.connected",
        ruleId: "rule-1",
        destinationType: "phone",
        label: "Billing",
        fallback: true,
      }),
    ).toMatchObject({ type: "escalation.connected", fallback: true });

    expect(
      parse({
        ...basePayload,
        type: "escalation.failed",
        ruleId: "rule-1",
        destinationType: "phone",
        label: "Billing",
        fallback: false,
        reason: "timeout",
      }),
    ).toMatchObject({ type: "escalation.failed", reason: "timeout" });

    expect(
      parse({
        ...basePayload,
        type: "escalation.dialing",
        ruleId: "rule-1",
        destinationType: "carrier-pigeon",
        label: "Billing",
        fallback: false,
      }),
    ).toBeNull();
    expect(
      parse({
        ...basePayload,
        type: "escalation.dialing",
        ruleId: "rule-1",
        destinationType: "SIP",
        fallback: false,
      }),
    ).toMatchObject({ destinationType: "sip", label: "" });
    expect(
      parse({
        ...basePayload,
        type: "escalation.dialing",
        destinationType: "phone",
        label: "Billing",
        fallback: false,
      }),
    ).toBeNull();

    expect(
      parse({ ...basePayload, type: "tool.call", tool: { name: "search" }, turnId: 2 }),
    ).toEqual({
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { name: "search" },
      turnId: 2,
      timestamp: 1,
    });

    expect(parse({ ...basePayload, type: "skill.call", skill: "demo-skill", turnId: 2 })).toEqual({
      type: "skill.call",
      conversationId: CONVERSATION_ID,
      skill: "demo-skill",
      turnId: 2,
      timestamp: 1,
    });

    expect(
      parse({
        ...basePayload,
        type: "timing",
        stage: "turn",
        turnId: 2,
        interrupted: false,
        voice_turn_timing: {
          stt_ms: 300,
          llm_first_token_ms: 500,
          tts_first_audio_ms: 800,
          turn_total_ms: 1200,
        },
      }),
    ).toEqual({
      type: "timing",
      conversationId: CONVERSATION_ID,
      stage: "turn",
      durationMs: undefined,
      turnId: 2,
      interrupted: false,
      voiceTurnTiming: turnTiming({ endpointingMs: null, callerToSpeakingMs: null }),
      timestamp: 1,
    });

    expect(
      parse({
        ...basePayload,
        type: "error",
        code: "invalid_config",
        message: "bad model",
        retryable: true,
      }),
    ).toEqual({
      type: "error",
      conversationId: CONVERSATION_ID,
      code: "invalid_config",
      message: "bad model",
      retryable: true,
      turnId: undefined,
      timestamp: 1,
    });

    expect(
      parse({ ...basePayload, type: "session.closed", reason: "user_initiated", code: 1000 }),
    ).toEqual({
      type: "session.closed",
      conversationId: CONVERSATION_ID,
      code: 1000,
      reason: "user_initiated",
      timestamp: 1,
    });
  });

  it("reads timing values as null when the worker leaves them unset", () => {
    const event = parse({
      ...basePayload,
      type: "timing",
      stage: "turn",
      turnId: 1,
      interrupted: true,
      voice_turn_timing: { stt_ms: 300, llm_first_token_ms: null, tts_first_audio_ms: null },
    });

    expect(event).toMatchObject({
      voiceTurnTiming: {
        sttMs: 300,
        llmFirstTokenMs: null,
        ttsFirstAudioMs: null,
        turnTotalMs: null,
        endpointingMs: null,
        callerToSpeakingMs: null,
        ttftMs: null,
        durationMs: null,
      },
    });
  });

  it("ignores other topics", () => {
    expect(
      parse({ ...basePayload, type: "session.state", state: "idle" }, "other.topic"),
    ).toBeNull();
    expect(
      parse({ ...basePayload, type: "session.state", state: "idle" }, VOICE_EVENT_TOPIC),
    ).not.toBeNull();
  });

  it("ignores malformed JSON", () => {
    expect(parseVoiceEvent(new TextEncoder().encode("{not-json"))).toBeNull();
    expect(parseVoiceEvent(new Uint8Array())).toBeNull();
  });

  it("ignores unknown event types", () => {
    expect(parse({ ...basePayload, type: "agent.thought" })).toBeNull();
  });

  it("requires a type and conversation id", () => {
    expect(parse({ conversationId: CONVERSATION_ID })).toBeNull();
    expect(parse({ type: "session.state", state: "idle" })).toBeNull();
  });

  it("rejects transcripts with an unknown role or missing text", () => {
    expect(
      parse({ ...basePayload, type: "transcript.final", role: "system", text: "x" }),
    ).toBeNull();
    expect(parse({ ...basePayload, type: "transcript.final", role: "user" })).toBeNull();
    expect(
      parse({ ...basePayload, type: "transcript.interim", role: "assistant", text: "x" }),
    ).toBeNull();
    expect(parse({ ...basePayload, type: "transcript.interim", role: "user" })).toBeNull();
  });

  it("rejects timing with an unknown stage", () => {
    expect(parse({ ...basePayload, type: "timing", stage: "call" })).toBeNull();
  });
});

describe("applyVoiceEvent", () => {
  it("records the server-authored consent state per purpose", () => {
    const granted = applyVoiceEvent(
      activeSnapshot(),
      parse({
        ...basePayload,
        type: "consent.state",
        purpose: "audio_recording",
        decision: "granted",
        method: "voice",
      })!,
    );
    expect(granted.consents.audio_recording).toEqual({ decision: "granted", method: "voice" });

    const withdrawn = applyVoiceEvent(
      granted,
      parse({
        ...basePayload,
        type: "consent.state",
        purpose: "audio_recording",
        decision: "withdrawn",
        method: "voice",
      })!,
    );
    expect(withdrawn.consents.audio_recording).toEqual({
      decision: "withdrawn",
      method: "voice",
    });
  });

  it("maps worker states to call states while active", () => {
    const snapshot = activeSnapshot();
    const stateEvent = (state: string): VoiceServerEvent => ({
      type: "session.state",
      conversationId: CONVERSATION_ID,
      state,
    });

    expect(applyVoiceEvent(snapshot, stateEvent("idle")).state).toBe("listening");
    expect(applyVoiceEvent(snapshot, stateEvent("processing")).state).toBe("thinking");
    expect(applyVoiceEvent(snapshot, stateEvent("speaking")).state).toBe("speaking");
    expect(applyVoiceEvent(snapshot, stateEvent("connecting")).state).toBe("connecting");
    expect(applyVoiceEvent(snapshot, stateEvent("sleeping")).state).toBe("listening");
  });

  it("ignores non-terminal events once the call is inactive", () => {
    const snapshot = createSnapshot();
    const event: VoiceServerEvent = {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "hello",
    };

    expect(applyVoiceEvent(snapshot, event)).toBe(snapshot);
  });

  it("adds caller turns for user transcripts", () => {
    const next = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "  book a call  ",
    });

    expect(next.turns).toEqual([{ id: "caller-1", speaker: "caller", text: "book a call" }]);
  });

  it("uses the worker timestamp when each turn first appears", () => {
    const createdAt = (seconds: number) => new Date(seconds * 1000).toISOString();

    const caller = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "hello",
      timestamp: 1_700_000_001.5,
    });
    expect(caller.turns[0].createdAt).toBe(createdAt(1_700_000_001.5));

    const withTool = applyVoiceEvent(activeSnapshot(), {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { name: "search" },
      turnId: 3,
      timestamp: 1_700_000_002,
    });
    expect(withTool.turns[0].createdAt).toBe(createdAt(1_700_000_002));

    const withText = applyVoiceEvent(withTool, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "found it",
      turnId: 3,
      timestamp: 1_700_000_003,
    });
    expect(withText.turns[0].createdAt).toBe(createdAt(1_700_000_002));

    const assistant = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "hello",
      turnId: 4,
      timestamp: 1_700_000_004,
    });
    expect(assistant.turns[0].createdAt).toBe(createdAt(1_700_000_004));
  });

  it("leaves the created time unset when the worker sends no timestamp", () => {
    const next = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "hello",
    });

    expect(next.turns[0].createdAt).toBeUndefined();
  });

  it("replaces the caller interim caption as the transcript grows and finalizes it", () => {
    const first = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.interim",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "book",
    });
    const second = applyVoiceEvent(first, {
      type: "transcript.interim",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "book a call",
    });

    expect(second.turns).toEqual([
      { id: "caller-interim-1", speaker: "caller", text: "book a call", isInterim: true },
    ]);

    const final = applyVoiceEvent(second, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "book a call today",
    });

    expect(final.turns).toEqual([{ id: "caller-2", speaker: "caller", text: "book a call today" }]);
  });

  it("keeps a caller interim caption separate from an earlier finalized caller turn", () => {
    const first = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "hello",
    });
    const next = applyVoiceEvent(first, {
      type: "transcript.interim",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "and",
    });

    expect(next.turns).toEqual([
      { id: "caller-1", speaker: "caller", text: "hello" },
      { id: "caller-interim-2", speaker: "caller", text: "and", isInterim: true },
    ]);
  });

  it("keeps one live interim caption when a tool placeholder splits an utterance", () => {
    const interim = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.interim",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "book",
    });
    const withTool = applyVoiceEvent(interim, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { name: "create_ticket" },
      turnId: 1,
    });
    const nextInterim = applyVoiceEvent(withTool, {
      type: "transcript.interim",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "book a call",
    });

    const ids = nextInterim.turns.map((turn) => turn.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(nextInterim.turns).toEqual([
      { id: "caller-interim-1", speaker: "caller", text: "book a call", isInterim: true },
      {
        id: "turn-1",
        speaker: "agent",
        text: "",
        toolCalls: [{ name: "create_ticket", isRunning: true }],
      },
    ]);

    const final = applyVoiceEvent(nextInterim, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "book a call",
    });

    expect(final.turns).toEqual([
      { id: "caller-3", speaker: "caller", text: "book a call" },
      {
        id: "turn-1",
        speaker: "agent",
        text: "",
        toolCalls: [{ name: "create_ticket", isRunning: true }],
      },
    ]);

    const followUpInterim = applyVoiceEvent(final, {
      type: "transcript.interim",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "today",
    });
    const followUpFinal = applyVoiceEvent(followUpInterim, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "today",
    });

    expect(followUpFinal.turns.map((turn) => turn.id)).toEqual(["caller-3", "caller-4", "turn-1"]);
  });

  it("keys assistant turns by turnId and updates the existing turn", () => {
    const first = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "first",
      turnId: 3,
    });
    const second = applyVoiceEvent(first, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "second",
      turnId: 3,
    });

    expect(second.turns).toEqual([{ id: "turn-3", speaker: "agent", text: "second" }]);
  });

  it("keeps the spoken introduction and the first reply as separate turns", () => {
    const withIntro = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Hi Alice from Acme.",
      turnId: 0,
    });
    const withReply = applyVoiceEvent(withIntro, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "How can I help?",
      turnId: 1,
    });

    expect(withReply.turns).toEqual([
      { id: "turn-0", speaker: "agent", text: "Hi Alice from Acme." },
      { id: "turn-1", speaker: "agent", text: "How can I help?" },
    ]);
  });

  it("creates a running tool placeholder when the tool arrives before the text", () => {
    const withTool = applyVoiceEvent(activeSnapshot(), {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { name: "create_ticket" },
      turnId: 4,
    });

    expect(withTool.turns).toEqual([
      {
        id: "turn-4",
        speaker: "agent",
        text: "",
        toolCalls: [{ name: "create_ticket", isRunning: true }],
      },
    ]);

    const withText = applyVoiceEvent(withTool, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Ticket created.",
      turnId: 4,
    });

    expect(withText.turns[0]).toEqual({
      id: "turn-4",
      speaker: "agent",
      text: "Ticket created.",
      toolCalls: [{ name: "create_ticket", isRunning: false }],
    });
  });

  it("keeps realtime end-call history free of empty turns before the goodbye", () => {
    const intro = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Hi, this is Acme.",
      turnId: 0,
    });
    const orphanTiming = applyVoiceEvent(intro, {
      type: "timing",
      conversationId: CONVERSATION_ID,
      stage: "turn",
      interrupted: false,
      voiceTurnTiming: turnTiming({ durationMs: 6575 }),
    });
    const caller = applyVoiceEvent(orphanTiming, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "End the call.",
    });
    const invoked = applyVoiceEvent(caller, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { tool_call_id: "call-1", name: "end_call", args: {} },
    });
    const completed = applyVoiceEvent(invoked, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: {
        tool_call_id: "call-1",
        name: "end_call",
        status: "success",
        content: "The call will disconnect after your goodbye.",
        duration_ms: 0,
      },
    });
    const goodbye = applyVoiceEvent(completed, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Goodbye.",
      turnId: 1,
    });

    expect(goodbye.turns).toEqual([
      { id: "turn-0", speaker: "agent", text: "Hi, this is Acme." },
      { id: "caller-2", speaker: "caller", text: "End the call." },
      {
        id: "turn-1",
        speaker: "agent",
        text: "Goodbye.",
        toolCalls: [
          {
            name: "end_call",
            callId: "call-1",
            status: "success",
            content: "The call will disconnect after your goodbye.",
            durationMs: 0,
            isRunning: false,
          },
        ],
      },
    ]);
  });

  it("fills the realtime tool placeholder with the reply that follows", () => {
    const withTool = applyVoiceEvent(activeSnapshot(), {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { name: "create_ticket" },
    });
    const withText = applyVoiceEvent(withTool, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Ticket created.",
    });

    expect(withText.turns).toEqual([
      {
        id: "turn-1",
        speaker: "agent",
        text: "Ticket created.",
        toolCalls: [{ name: "create_ticket", isRunning: false }],
      },
    ]);
  });

  it("starts a new placeholder when a realtime tool call follows a spoken reply", () => {
    const withReply = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "First answer.",
      turnId: 1,
    });
    const withTool = applyVoiceEvent(withReply, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { name: "create_ticket" },
    });
    const withNext = applyVoiceEvent(withTool, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Ticket created.",
    });

    expect(withNext.turns).toEqual([
      { id: "turn-1", speaker: "agent", text: "First answer." },
      {
        id: "turn-2",
        speaker: "agent",
        text: "Ticket created.",
        toolCalls: [{ name: "create_ticket", isRunning: false }],
      },
    ]);
  });

  it("gives a fallback annotation a free id when turn ids skip", () => {
    const withReply = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "First answer.",
      turnId: 2,
    });
    const withTool = applyVoiceEvent(withReply, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { name: "create_ticket" },
    });

    expect(withTool.turns.map((turn) => turn.id)).toEqual(["turn-2", "turn-3"]);
  });

  it("shows configured skills on the first reply turn", () => {
    const withSkill = applyVoiceEvent(activeSnapshot(), {
      type: "skill.call",
      conversationId: CONVERSATION_ID,
      skill: "demo-skill",
    });
    const withText = applyVoiceEvent(withSkill, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Hello.",
    });

    expect(withText.turns).toEqual([
      {
        id: "turn-1",
        speaker: "agent",
        text: "Hello.",
        skillCalls: ["demo-skill"],
      },
    ]);
  });

  it("keeps the skill chip with the reply when the caller speaks first", () => {
    const withSkill = applyVoiceEvent(activeSnapshot(), {
      type: "skill.call",
      conversationId: CONVERSATION_ID,
      skill: "demo-skill",
    });
    const withCaller = applyVoiceEvent(withSkill, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "Hi.",
    });
    const withReply = applyVoiceEvent(withCaller, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Hello.",
    });

    expect(withReply.turns).toEqual([
      { id: "caller-2", speaker: "caller", text: "Hi." },
      { id: "turn-1", speaker: "agent", text: "Hello.", skillCalls: ["demo-skill"] },
    ]);
  });

  it("moves a skill placeholder onto the first reply after an introduction", () => {
    const withIntro = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Hi Alice from Acme.",
      turnId: 0,
    });
    const withSkill = applyVoiceEvent(withIntro, {
      type: "skill.call",
      conversationId: CONVERSATION_ID,
      skill: "demo-skill",
    });
    const withReply = applyVoiceEvent(withSkill, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "How can I help?",
      turnId: 1,
    });

    expect(withReply.turns).toEqual([
      { id: "turn-0", speaker: "agent", text: "Hi Alice from Acme." },
      {
        id: "turn-1",
        speaker: "agent",
        text: "How can I help?",
        skillCalls: ["demo-skill"],
      },
    ]);
  });

  it("keeps a skill call keyed by turnId when the worker sends one", () => {
    const withTurn = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Done.",
      turnId: 7,
    });
    const withSkill = applyVoiceEvent(withTurn, {
      type: "skill.call",
      conversationId: CONVERSATION_ID,
      skill: "demo-skill",
      turnId: 7,
    });

    expect(withSkill.turns[0]).toEqual({
      id: "turn-7",
      speaker: "agent",
      text: "Done.",
      skillCalls: ["demo-skill"],
    });
  });

  it("adds a completed tool call when the turn already has text", () => {
    const withText = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Done.",
      turnId: 5,
    });
    const withTool = applyVoiceEvent(withText, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: "search",
      turnId: 5,
    });

    expect(withTool.turns[0].toolCalls).toEqual([{ name: "search" }]);
  });

  it("shows one chip per call when the invocation and completion events share a call id", () => {
    const invoked = applyVoiceEvent(activeSnapshot(), {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { tool_call_id: "call-1", name: "end_call", args: {} },
      turnId: 4,
    });
    const completed = applyVoiceEvent(invoked, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { tool_call_id: "call-1", name: "end_call", status: "success", content: "ok" },
      turnId: 4,
    });

    expect(invoked.turns[0].toolCalls).toEqual([
      { name: "end_call", callId: "call-1", isRunning: true },
    ]);
    expect(completed.turns[0].toolCalls).toEqual([
      {
        name: "end_call",
        callId: "call-1",
        isRunning: false,
        status: "success",
        content: "ok",
      },
    ]);
  });

  it("records the completion status and duration on a running hold call", () => {
    const invoked = applyVoiceEvent(activeSnapshot(), {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { tool_call_id: "call-2", name: "hold_call", args: { duration_seconds: 60 } },
      turnId: 4,
    });
    const completed = applyVoiceEvent(invoked, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: {
        tool_call_id: "call-2",
        name: "hold_call",
        status: "success",
        content: "Call is on hold",
        duration_ms: 12,
      },
      turnId: 4,
    });

    expect(completed.turns[0].toolCalls).toEqual([
      {
        name: "hold_call",
        callId: "call-2",
        isRunning: false,
        status: "success",
        content: "Call is on hold",
        durationMs: 12,
      },
    ]);
  });

  it("marks a failed call-control tool completion as not running with its error status", () => {
    const invoked = applyVoiceEvent(activeSnapshot(), {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { tool_call_id: "call-3", name: "hold_call", args: {} },
      turnId: 4,
    });
    const completed = applyVoiceEvent(invoked, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { tool_call_id: "call-3", name: "hold_call", status: "error", content: "blocked" },
      turnId: 4,
    });

    expect(completed.turns[0].toolCalls).toEqual([
      {
        name: "hold_call",
        callId: "call-3",
        isRunning: false,
        status: "error",
        content: "blocked",
      },
    ]);
  });

  it("keeps separate chips for different call ids in one turn", () => {
    const first = applyVoiceEvent(activeSnapshot(), {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { tool_call_id: "call-1", name: "lookup" },
      turnId: 4,
    });
    const second = applyVoiceEvent(first, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { tool_call_id: "call-2", name: "lookup" },
      turnId: 4,
    });

    expect(second.turns[0].toolCalls).toHaveLength(2);
  });

  it("extracts the tool label from the engine payload and falls back to Tool", () => {
    const labelFor = (tool: unknown) => {
      const next = applyVoiceEvent(activeSnapshot(), {
        type: "tool.call",
        conversationId: CONVERSATION_ID,
        tool,
        turnId: 1,
      });
      return next.turns[0].toolCalls?.[0].name;
    };

    expect(labelFor("lookup")).toBe("lookup");
    expect(labelFor({ name: "name_tool" })).toBe("name_tool");
    expect(labelFor({ tool: "tool_field" })).toBe("tool_field");
    expect(labelFor({ tool_name: "tool_name_field" })).toBe("tool_name_field");
    expect(labelFor({ arguments: {} })).toBe("Tool");
    expect(labelFor(null)).toBe("Tool");
  });

  it("attaches timing when the turn carries a measurement and skips empty or interrupted turns", () => {
    const withTurn = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "hello",
      turnId: 6,
    });
    const timingEvent = (voiceTurnTiming: VoiceTurnTiming): VoiceServerEvent => ({
      type: "timing",
      conversationId: CONVERSATION_ID,
      stage: "turn",
      turnId: 6,
      interrupted: false,
      voiceTurnTiming,
    });

    const withLatency = applyVoiceEvent(withTurn, timingEvent(turnTiming()));
    expect(withLatency.turns[0].latency).toEqual({
      speechToTextMs: 300,
      endpointingMs: 250,
      firstTokenMs: 500,
      firstAudioMs: 800,
      callerToSpeakingMs: 1350,
      ttftMs: null,
      durationMs: null,
    });

    const realtime = applyVoiceEvent(
      withTurn,
      timingEvent(
        turnTiming({
          sttMs: null,
          llmFirstTokenMs: null,
          ttsFirstAudioMs: null,
          turnTotalMs: null,
          endpointingMs: null,
          callerToSpeakingMs: null,
          ttftMs: 420,
          durationMs: 2100,
        }),
      ),
    );
    expect(realtime.turns[0].latency).toMatchObject({ ttftMs: 420, durationMs: 2100 });

    const empty = applyVoiceEvent(
      withTurn,
      timingEvent(
        turnTiming({
          sttMs: null,
          llmFirstTokenMs: null,
          ttsFirstAudioMs: null,
          turnTotalMs: null,
          endpointingMs: null,
          callerToSpeakingMs: null,
        }),
      ),
    );
    expect(empty.turns[0].latency).toBeUndefined();

    const interrupted = applyVoiceEvent(withTurn, {
      type: "timing",
      conversationId: CONVERSATION_ID,
      stage: "turn",
      turnId: 6,
      interrupted: true,
      voiceTurnTiming: turnTiming(),
    });
    expect(interrupted.turns[0].latency).toBeUndefined();
  });

  it("drops turn timing that has no matching reply instead of creating an empty turn", () => {
    const withIntro = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Hi, this is Acme.",
      turnId: 0,
    });

    const orphan = applyVoiceEvent(withIntro, {
      type: "timing",
      conversationId: CONVERSATION_ID,
      stage: "turn",
      interrupted: false,
      voiceTurnTiming: turnTiming(),
    });
    expect(orphan.turns).toEqual(withIntro.turns);

    const unknownTurn = applyVoiceEvent(withIntro, {
      type: "timing",
      conversationId: CONVERSATION_ID,
      stage: "turn",
      turnId: 7,
      interrupted: false,
      voiceTurnTiming: turnTiming(),
    });
    expect(unknownTurn.turns).toEqual(withIntro.turns);
  });

  it("records session and connection timing without touching turn latency", () => {
    const snapshot = activeSnapshot();
    const withSession = applyVoiceEvent(snapshot, {
      type: "timing",
      conversationId: CONVERSATION_ID,
      stage: "session",
      durationMs: 10_000,
    });
    expect(withSession.sessionDurationMs).toBe(10_000);
    expect(withSession.turns).toBe(snapshot.turns);

    const withConnection = applyVoiceEvent(snapshot, {
      type: "timing",
      conversationId: CONVERSATION_ID,
      stage: "connection",
      voiceConnectionTiming: {
        dispatchWaitMs: 120,
        connectMs: 200,
        settingsMs: 80,
        callerJoinMs: 300,
        agentStartMs: 900,
        totalMs: 1600,
      },
    });
    expect(withConnection.connectionTiming).toEqual({
      dispatchWaitMs: 120,
      connectMs: 200,
      settingsMs: 80,
      callerJoinMs: 300,
      agentStartMs: 900,
      totalMs: 1600,
    });
  });

  it("reports what the requested noise filter is doing", () => {
    const connection = (extra: Record<string, unknown>) =>
      applyVoiceEvent(
        activeSnapshot(),
        parse({ ...basePayload, type: "timing", stage: "connection", ...extra })!,
      );

    expect(connection({ noiseCancellation: "standard" }).noiseFilterStatus).toBe("learning");
    expect(connection({ noiseCancellation: "none" }).noiseFilterStatus).toBe("off");
    expect(connection({}).noiseFilterStatus).toBeNull();

    const state = (value: string) =>
      parse({ ...basePayload, type: "noise_cancellation.state", state: value });
    expect(applyVoiceEvent(activeSnapshot(), state("on")!).noiseFilterStatus).toBe("on");
    expect(applyVoiceEvent(activeSnapshot(), state("behind")!).noiseFilterStatus).toBe("behind");
    expect(state("unknown")).toBeNull();
  });

  it("decodes connection timing and full turn timing fields", () => {
    const connection = parse({
      ...basePayload,
      type: "timing",
      stage: "connection",
      voice_connection_timing: {
        dispatch_wait_ms: 120,
        connect_ms: 200,
        settings_ms: 80,
        caller_join_ms: 300,
        agent_start_ms: 900,
        total_ms: 1600,
      },
    });
    expect(connection).toMatchObject({
      type: "timing",
      stage: "connection",
      voiceConnectionTiming: {
        dispatchWaitMs: 120,
        connectMs: 200,
        settingsMs: 80,
        callerJoinMs: 300,
        agentStartMs: 900,
        totalMs: 1600,
      },
    });

    const turn = parse({
      ...basePayload,
      type: "timing",
      stage: "turn",
      turnId: 4,
      firstDeltaMs: 90,
      voice_turn_timing: {
        stt_ms: 100,
        llm_first_token_ms: 200,
        tts_first_audio_ms: 300,
        turn_total_ms: 900,
        endpointing_ms: 50,
        caller_to_speaking_ms: 700,
        ttft_ms: null,
        duration_ms: null,
        engine: "pipeline",
        turn_kind: "reply",
        turn_index: 1,
        first_delta_ms: 95,
        t1_vad_end_ms: 10,
        t2_eot_ms: 20,
        t3_stt_final_ms: 30,
        t4_llm_start_ms: 40,
        t5_first_token_ms: 50,
        t6_tts_start_ms: 60,
        t7_first_tts_frame_ms: 70,
        t8_first_publish_ms: 80,
        tts_streamed: true,
      },
    });
    expect(turn).toMatchObject({
      type: "timing",
      voiceTurnTiming: {
        engine: "pipeline",
        turnKind: "reply",
        turnIndex: 1,
        firstDeltaMs: 95,
        t1VadEndMs: 10,
        t2EotMs: 20,
        t3SttFinalMs: 30,
        t4LlmStartMs: 40,
        t5FirstTokenMs: 50,
        t6TtsStartMs: 60,
        t7FirstTtsFrameMs: 70,
        t8FirstPublishMs: 80,
        ttsStreamed: true,
      },
    });
  });

  it("keeps the full turn timing when attaching latency", () => {
    const withTurn = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "hello",
      turnId: 6,
    });
    const withTiming = applyVoiceEvent(withTurn, {
      type: "timing",
      conversationId: CONVERSATION_ID,
      stage: "turn",
      turnId: 6,
      voiceTurnTiming: turnTiming({
        engine: "realtime",
        turnKind: "response",
        t1VadEndMs: 10,
        t8FirstPublishMs: 80,
        ttsStreamed: false,
      }),
    });

    expect(withTiming.turns[0].latency).toMatchObject({
      engine: "realtime",
      turnKind: "response",
      t1VadEndMs: 10,
      t8FirstPublishMs: 80,
      ttsStreamed: false,
    });
  });

  it("keeps the call active when the worker reports a recoverable error", () => {
    const next = applyVoiceEvent(activeSnapshot(), {
      type: "error",
      conversationId: CONVERSATION_ID,
      code: "invalid_config",
      message: "STT model missing",
      retryable: false,
    });

    expect(next.isActive).toBe(true);
    expect(next.state).toBe("listening");
    expect(next.error).toEqual({
      code: "invalid_config",
      message: "STT model missing",
      retryable: false,
    });
  });

  it("clears a previous error once the session makes progress", () => {
    const failed = applyVoiceEvent(activeSnapshot(), {
      type: "error",
      conversationId: CONVERSATION_ID,
      code: "invalid_config",
      message: "STT model missing",
      retryable: true,
    });
    expect(failed.error).not.toBeNull();

    const recovered = applyVoiceEvent(failed, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "hello",
    });

    expect(recovered.error).toBeNull();
    expect(recovered.isActive).toBe(true);
  });

  it("ends the call on a normal close", () => {
    const next = applyVoiceEvent(activeSnapshot(), {
      type: "session.closed",
      conversationId: CONVERSATION_ID,
      code: 1000,
      reason: "user_initiated",
    });

    expect(next).toMatchObject({ state: "ended", isActive: false, needsAudioResume: false });
  });

  it("reports a failed close code as an error", () => {
    const next = applyVoiceEvent(activeSnapshot(), {
      type: "session.closed",
      conversationId: CONVERSATION_ID,
      code: 4403,
      reason: "credentials_unavailable",
    });

    expect(next.state).toBe("error");
    expect(next.isActive).toBe(false);
    expect(next.error?.code).toBe("4403");
    expect(next.error?.retryable).toBe(false);
  });

  it("handles a close without a code as an error", () => {
    const next = applyVoiceEvent(activeSnapshot(), {
      type: "session.closed",
      conversationId: CONVERSATION_ID,
    });

    expect(next.state).toBe("error");
    expect(next.error?.code).toBe("unknown");
  });

  it("keeps caller and agent turns in arrival order", () => {
    const afterCaller = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "hello",
    });
    const afterAgent = applyVoiceEvent(afterCaller, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "hi there",
      turnId: 1,
    });

    expect(afterAgent.turns.map((turn) => turn.speaker)).toEqual(["caller", "agent"]);
  });

  it("tracks the latest escalation attempt", () => {
    const simulated = applyVoiceEvent(activeSnapshot(), {
      type: "escalation.simulated",
      conversationId: CONVERSATION_ID,
      ruleId: "rule-2",
      destinationType: "sip",
      label: "Support",
      fallbackChain: ["sip", "phone", "reprompt"],
    });

    expect(simulated.escalation).toEqual({
      phase: "simulated",
      ruleId: "rule-2",
      destinationType: "sip",
      label: "Support",
      fallback: false,
      fallbackChain: ["sip", "phone", "reprompt"],
    });

    const failed = applyVoiceEvent(simulated, {
      type: "escalation.failed",
      conversationId: CONVERSATION_ID,
      ruleId: "rule-2",
      destinationType: "sip",
      label: "Support",
      fallback: true,
      reason: "sip_rejected",
    });

    expect(failed.escalation).toMatchObject({
      phase: "failed",
      fallback: true,
      reason: "sip_rejected",
    });

    const connected = applyVoiceEvent(failed, {
      type: "escalation.connected",
      conversationId: CONVERSATION_ID,
      ruleId: "rule-2",
      destinationType: "sip",
      label: "Support",
      fallback: true,
    });

    expect(connected.escalation).toMatchObject({ phase: "connected", fallback: true });
  });

  it("clears the escalation state when the call ends", () => {
    const dialing = applyVoiceEvent(activeSnapshot(), {
      type: "escalation.dialing",
      conversationId: CONVERSATION_ID,
      ruleId: "rule-1",
      destinationType: "phone",
      label: "Billing",
      fallback: false,
    });
    const ended = applyVoiceEvent(dialing, {
      type: "session.closed",
      conversationId: CONVERSATION_ID,
      code: 1000,
    });
    expect(ended.escalation).toBeNull();

    const hungUp = toEndedVoiceCallSnapshot(dialing);
    expect(hungUp.escalation).toBeNull();
    expect(hungUp.handover).toBeNull();
  });

  it("maps the transferred session state and human identity", () => {
    const connected = applyVoiceEvent(activeSnapshot(), {
      type: "escalation.connected",
      conversationId: CONVERSATION_ID,
      ruleId: "rule-1",
      destinationType: "phone",
      label: "Billing",
      fallback: false,
      humanIdentity: "human-1",
    });
    expect(connected.escalation).toMatchObject({
      phase: "connected",
      humanIdentity: "human-1",
    });

    const transferred = applyVoiceEvent(connected, {
      type: "session.state",
      conversationId: CONVERSATION_ID,
      state: "transferred",
    });
    expect(transferred.state).toBe("transferred");
    expect(transferred.escalation?.phase).toBe("transferred");

    const resumed = applyVoiceEvent(transferred, {
      type: "escalation.ended",
      conversationId: CONVERSATION_ID,
      ruleId: "rule-1",
      destinationType: "phone",
      label: "Billing",
    });
    expect(resumed.escalation?.phase).toBe("ended");
    expect(resumed.escalation?.humanIdentity).toBe("human-1");
  });

  it("parses and tracks escalation ended events", () => {
    const event = parse({
      ...basePayload,
      type: "escalation.ended",
      ruleId: "rule-1",
      destinationType: "phone",
      label: "Billing",
    });
    expect(event).toEqual({
      type: "escalation.ended",
      conversationId: CONVERSATION_ID,
      ruleId: "rule-1",
      destinationType: "phone",
      label: "Billing",
      timestamp: 1,
    });
    expect(event && applyVoiceEvent(activeSnapshot(), event).escalation?.phase).toBe("ended");
  });

  it("parses and tracks escalation declined events", () => {
    const event = parse({
      ...basePayload,
      type: "escalation.declined",
      ruleId: "rule-1",
      destinationType: "phone",
      label: "Billing",
      fallback: false,
    });
    expect(event).toMatchObject({
      type: "escalation.declined",
      ruleId: "rule-1",
      destinationType: "phone",
      label: "Billing",
    });
    expect(event && applyVoiceEvent(activeSnapshot(), event).escalation?.phase).toBe("declined");
  });
});

describe("applyVoiceEvent error lifetime", () => {
  const workerError = (snapshot: VoiceCallSnapshot) =>
    applyVoiceEvent(snapshot, {
      type: "error",
      conversationId: CONVERSATION_ID,
      code: "tool_failed",
      message: "The booking tool failed.",
      retryable: true,
    });

  it("keeps an error visible while the agent keeps talking", () => {
    let next = workerError(activeSnapshot());
    next = applyVoiceEvent(next, {
      type: "session.state",
      conversationId: CONVERSATION_ID,
      state: "speaking",
    });
    next = applyVoiceEvent(next, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Sorry about that.",
      turnId: 1,
    });
    next = applyVoiceEvent(next, {
      type: "transcript.interim",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "ok",
    });

    expect(next.error?.message).toBe("The booking tool failed.");
  });

  it("explains a failed close code in plain language", () => {
    const messages = [1011, 4400, 4403, undefined].map(
      (code) =>
        applyVoiceEvent(activeSnapshot(), {
          type: "session.closed",
          conversationId: CONVERSATION_ID,
          code,
        }).error?.message ?? "",
    );

    for (const message of messages) expect(message).not.toMatch(/code|\d{4}/i);
    expect(new Set(messages).size).toBe(messages.length);
  });

  it("keeps the worker's reason when a close follows its error", () => {
    const next = applyVoiceEvent(workerError(activeSnapshot()), {
      type: "session.closed",
      conversationId: CONVERSATION_ID,
      code: 1011,
    });

    expect(next.state).toBe("error");
    expect(next.error?.message).toBe("The booking tool failed.");
  });
});

describe("applyVoiceEvent partial captions", () => {
  const interim = (text: string): VoiceServerEvent => ({
    type: "transcript.interim",
    conversationId: CONVERSATION_ID,
    role: "user",
    text,
  });
  const reply = (text: string, turnId: number): VoiceServerEvent => ({
    type: "transcript.final",
    conversationId: CONVERSATION_ID,
    role: "assistant",
    text,
    turnId,
  });

  it("drops an abandoned partial once the agent has replied", () => {
    let next = applyVoiceEvent(activeSnapshot(), interim("um"));
    next = applyVoiceEvent(next, reply("How can I help?", 1));
    next = applyVoiceEvent(next, interim("book a table"));

    expect(next.turns).toEqual([
      { id: "turn-1", speaker: "agent", text: "How can I help?" },
      { id: "caller-interim-2", speaker: "caller", text: "book a table", isInterim: true },
    ]);
  });

  it("places a final caller turn below the previous reply", () => {
    let next = applyVoiceEvent(activeSnapshot(), interim("um"));
    next = applyVoiceEvent(next, reply("How can I help?", 1));
    next = applyVoiceEvent(next, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "book a table",
    });

    expect(next.turns.map((turn) => turn.text)).toEqual(["How can I help?", "book a table"]);
  });

  it("drops partial captions when the worker closes the call", () => {
    const next = applyVoiceEvent(applyVoiceEvent(activeSnapshot(), interim("hel")), {
      type: "session.closed",
      conversationId: CONVERSATION_ID,
      code: 1000,
    });

    expect(next.turns).toEqual([]);
  });

  it("drops partial captions when the caller hangs up", () => {
    const ended = toEndedVoiceCallSnapshot(applyVoiceEvent(activeSnapshot(), interim("hel")));

    expect(ended).toMatchObject({ state: "ended", isActive: false, turns: [] });
  });
});

describe("attachHeardMs", () => {
  const caller = { id: "caller-1", speaker: "caller" as const, text: "hi" };
  const reply = { id: "turn-1", speaker: "agent" as const, text: "Hello" };

  it("puts the wait on the reply that follows the caller", () => {
    const next = attachHeardMs(activeSnapshot({ turns: [caller, reply] }), 640);

    expect(next?.turns.at(-1)).toEqual({ ...reply, heardMs: 640 });
  });

  it("waits while the reply has not arrived", () => {
    expect(attachHeardMs(activeSnapshot({ turns: [reply, caller] }), 640)).toBeNull();
  });

  it("never puts the wait on a greeting", () => {
    expect(attachHeardMs(activeSnapshot({ turns: [reply] }), 640)).toBeNull();
  });

  it("keeps a wait already recorded for the reply", () => {
    const turns = [caller, { ...reply, heardMs: 500 }];

    expect(attachHeardMs(activeSnapshot({ turns }), 640)).toBeNull();
  });

  it("ignores handover dividers when choosing the reply", () => {
    const handover = {
      id: "handover-1",
      speaker: "agent" as const,
      text: "",
      handover: {
        requestId: "request-1",
        phase: "completed" as const,
        from: PRIMARY_AGENT,
        to: MANAGER_AGENT,
      },
    };

    expect(attachHeardMs(activeSnapshot({ turns: [caller, handover] }), 640)).toBeNull();

    const afterDivider = attachHeardMs(activeSnapshot({ turns: [caller, handover, reply] }), 640);
    expect(afterDivider?.turns.at(-1)).toEqual({ ...reply, heardMs: 640 });
    expect(afterDivider?.turns[1]?.heardMs).toBeUndefined();

    const beforeDivider = attachHeardMs(activeSnapshot({ turns: [caller, reply, handover] }), 640);
    expect(beforeDivider?.turns[1]).toEqual({ ...reply, heardMs: 640 });
    expect(beforeDivider?.turns[2]?.heardMs).toBeUndefined();
  });
});

const PRIMARY_AGENT = {
  id: "flow-primary",
  name: "Support Agent",
  versionId: "version-primary",
  role: "primary" as const,
  depth: 0,
};

const MANAGER_AGENT = {
  id: "flow-manager",
  name: "Billing Manager",
  versionId: "version-manager",
  role: "manager" as const,
  depth: 1,
};

describe("agent identity and handover", () => {
  it("decodes agent and handover events", () => {
    expect(
      parse({ ...basePayload, type: "agent.state", agent: PRIMARY_AGENT, reason: "session_start" }),
    ).toEqual({
      type: "agent.state",
      conversationId: CONVERSATION_ID,
      agent: PRIMARY_AGENT,
      reason: "session_start",
      timestamp: 1,
    });

    expect(
      parse({
        ...basePayload,
        type: "handover.started",
        requestId: "request-1",
        from: PRIMARY_AGENT,
        to: MANAGER_AGENT,
        reason: "billing dispute",
      }),
    ).toEqual({
      type: "handover.started",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
      reason: "billing dispute",
      timestamp: 1,
    });

    expect(
      parse({
        ...basePayload,
        type: "handover.completed",
        requestId: "request-1",
        from: PRIMARY_AGENT,
        to: MANAGER_AGENT,
      }),
    ).toEqual({
      type: "handover.completed",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
      timestamp: 1,
    });

    expect(
      parse({
        ...basePayload,
        type: "handover.failed",
        requestId: "request-1",
        from: PRIMARY_AGENT,
        to: MANAGER_AGENT,
        code: "manager_unavailable",
        message: "The other agent could not be reached.",
      }),
    ).toEqual({
      type: "handover.failed",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
      code: "manager_unavailable",
      message: "The other agent could not be reached.",
      timestamp: 1,
    });
  });

  it("drops a handover without both identities", () => {
    expect(
      parse({
        ...basePayload,
        type: "handover.started",
        requestId: "request-1",
        from: PRIMARY_AGENT,
        reason: "missing target",
      }),
    ).toBeNull();
  });

  it("tracks the active agent and stamps the assistant turn", () => {
    const tracking = applyVoiceEvent(activeSnapshot(), {
      type: "agent.state",
      conversationId: CONVERSATION_ID,
      agent: PRIMARY_AGENT,
      reason: "session_start",
    });
    const replied = applyVoiceEvent(tracking, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "How can I help?",
      turnId: 1,
      agent: PRIMARY_AGENT,
    });

    expect(replied.activeAgent).toEqual(PRIMARY_AGENT);
    expect(replied.turns.at(-1)?.agent).toEqual(PRIMARY_AGENT);
  });

  it("moves a connecting call to listening on session start", () => {
    const connecting = createSnapshot({ state: "connecting", isActive: true });
    const listening = applyVoiceEvent(connecting, {
      type: "agent.state",
      conversationId: CONVERSATION_ID,
      agent: PRIMARY_AGENT,
      reason: "session_start",
    });

    expect(listening.activeAgent).toEqual(PRIMARY_AGENT);
    expect(listening.state).toBe("listening");
  });

  it("keeps the static fallback for a turn without identity", () => {
    const replied = applyVoiceEvent(activeSnapshot(), {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "How can I help?",
      turnId: 1,
    });

    expect(replied.turns.at(-1)?.agent).toBeUndefined();
  });

  it("shows a divider and switches the active agent on completion", () => {
    const started = applyVoiceEvent(activeSnapshot(), {
      type: "handover.started",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
      reason: "billing dispute",
    });
    const completed = applyVoiceEvent(started, {
      type: "handover.completed",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
    });

    expect(started.handover?.phase).toBe("started");
    expect(completed.activeAgent).toEqual(MANAGER_AGENT);
    expect(completed.turns.at(-1)?.handover?.phase).toBe("completed");
  });

  it("clears the banner once the manager answers", () => {
    const completed = applyVoiceEvent(activeSnapshot(), {
      type: "handover.completed",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
    });
    const replied = applyVoiceEvent(completed, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "I can refund that.",
      agent: MANAGER_AGENT,
    });

    expect(replied.handover).toBeNull();
    expect(replied.turns.at(-1)?.text).toBe("I can refund that.");
    expect(replied.turns.at(-1)?.agent).toEqual(MANAGER_AGENT);
  });

  it("starts a reply placeholder after the handover divider", () => {
    const completed = applyVoiceEvent(activeSnapshot(), {
      type: "handover.completed",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
    });

    const withTool = applyVoiceEvent(completed, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { name: "lookup_billing" },
    });

    expect(withTool.turns).toHaveLength(2);
    expect(withTool.turns[0]?.handover?.phase).toBe("completed");
    expect(withTool.turns[1]).toMatchObject({
      speaker: "agent",
      text: "",
      toolCalls: [{ name: "lookup_billing", isRunning: true }],
    });

    const greeted = applyVoiceEvent(withTool, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Hi, I'm Billing Manager.",
      agent: MANAGER_AGENT,
    });

    expect(greeted.turns).toHaveLength(2);
    expect(greeted.turns[0]?.handover?.phase).toBe("completed");
    expect(greeted.turns[1]).toMatchObject({
      speaker: "agent",
      text: "Hi, I'm Billing Manager.",
      agent: MANAGER_AGENT,
      toolCalls: [{ name: "lookup_billing", isRunning: false }],
    });
  });

  it("appends a greeting after the handover divider when no placeholder exists", () => {
    const completed = applyVoiceEvent(activeSnapshot(), {
      type: "handover.completed",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
    });

    const greeted = applyVoiceEvent(completed, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Hi, I'm Billing Manager.",
      agent: MANAGER_AGENT,
    });

    expect(greeted.turns).toHaveLength(2);
    expect(greeted.turns[0]?.handover?.phase).toBe("completed");
    expect(greeted.turns[1]).toMatchObject({
      speaker: "agent",
      text: "Hi, I'm Billing Manager.",
      agent: MANAGER_AGENT,
    });
  });

  it("moves a caller utterance above a pending reply placeholder", () => {
    const completed = applyVoiceEvent(activeSnapshot(), {
      type: "handover.completed",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
    });
    const withTool = applyVoiceEvent(completed, {
      type: "tool.call",
      conversationId: CONVERSATION_ID,
      tool: { name: "lookup_billing" },
    });

    const withInterim = applyVoiceEvent(withTool, {
      type: "transcript.interim",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "what is my balance",
    });

    expect(
      withInterim.turns.map((turn) => [turn.speaker, turn.text, turn.handover?.phase]),
    ).toEqual([
      ["agent", "", "completed"],
      ["caller", "what is my balance", undefined],
      ["agent", "", undefined],
    ]);

    const withFinal = applyVoiceEvent(withInterim, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "user",
      text: "what is my balance",
    });
    const answered = applyVoiceEvent(withFinal, {
      type: "transcript.final",
      conversationId: CONVERSATION_ID,
      role: "assistant",
      text: "Your balance is ten dollars.",
      agent: MANAGER_AGENT,
    });

    expect(answered.turns.map((turn) => [turn.speaker, turn.text])).toEqual([
      ["agent", ""],
      ["caller", "what is my balance"],
      ["agent", "Your balance is ten dollars."],
    ]);
    expect(answered.turns[0]?.handover?.phase).toBe("completed");
    expect(answered.turns[2]?.toolCalls).toEqual([{ name: "lookup_billing", isRunning: false }]);
  });

  it("keeps the current agent when the handover fails", () => {
    const failed = applyVoiceEvent(activeSnapshot({ activeAgent: PRIMARY_AGENT }), {
      type: "handover.failed",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
      code: "manager_unavailable",
      message: "The other agent could not be reached.",
    });

    expect(failed.activeAgent).toEqual(PRIMARY_AGENT);
    expect(failed.handover?.phase).toBe("failed");
  });

  it("decodes and tracks handover expiry and re-ask events", () => {
    const expired = parse({
      ...basePayload,
      type: "handover.expired",
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
    });
    expect(expired).toEqual({
      type: "handover.expired",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
      timestamp: 1,
    });

    const reask = parse({
      ...basePayload,
      type: "handover.reask",
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
      attempt: 2,
      question: "Should I hand you over?",
    });
    expect(reask).toEqual({
      type: "handover.reask",
      conversationId: CONVERSATION_ID,
      requestId: "request-1",
      from: PRIMARY_AGENT,
      to: MANAGER_AGENT,
      attempt: 2,
      question: "Should I hand you over?",
      timestamp: 1,
    });

    const expiredState = applyVoiceEvent(activeSnapshot(), expired!);
    expect(expiredState.handover).toMatchObject({
      phase: "expired",
      requestId: "request-1",
    });
    const reaskState = applyVoiceEvent(expiredState, reask!);
    expect(reaskState.handover).toMatchObject({
      phase: "reask",
      attempt: 2,
      question: "Should I hand you over?",
    });
  });
});
