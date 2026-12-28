import type {
  VoiceHistoryAnalysis,
  VoiceHistoryConversation,
  VoiceHistoryEnd,
  VoiceHistoryMessageRow,
  VoiceHistoryMode,
  VoiceHistorySession,
} from "./voice-history.type";

export type VoiceHistoryMessageInput = {
  id?: string | null;
  content: string;
  role: string;
  metadata?: Record<string, unknown> | null;
  createdOn: string | Date;
};

export type VoiceHistoryConversationInput = {
  id: string;
  flowVersionId?: string | null;
  channel?: string | null;
  voiceSource?: string | null;
  status?: string | null;
  createdOn: string | Date;
  lastModifiedOn?: string | Date | null;
  end?: VoiceHistoryEnd | null;
  analysis?: VoiceHistoryAnalysis | null;
};

export type VoiceHistorySessionInput =
  | {
      schemaVersion: number;
      recorded: boolean;
      mode: string;
      config?: Record<string, unknown> | null;
    }
  | null
  | undefined;

const toIsoString = (value: string | Date): string =>
  value instanceof Date ? value.toISOString() : String(value);

const toSessionMode = (mode: string): VoiceHistoryMode =>
  mode === "test" || mode === "live" || mode === "not_recorded" ? mode : "not_recorded";

export const toVoiceHistorySession = (
  session: VoiceHistorySessionInput,
): VoiceHistorySession | null => {
  if (!session) return null;
  return {
    schemaVersion: session.schemaVersion,
    recorded: session.recorded,
    mode: toSessionMode(session.mode),
    config: (session.config ?? null) as Record<string, unknown> | null,
  };
};

export const toVoiceHistoryConversation = (
  conversation: VoiceHistoryConversationInput,
): VoiceHistoryConversation => ({
  id: conversation.id,
  flowVersionId: conversation.flowVersionId ?? null,
  channel: conversation.channel ?? null,
  voiceSource: conversation.voiceSource ?? null,
  status: conversation.status ?? null,
  createdOn: toIsoString(conversation.createdOn),
  lastModifiedOn:
    conversation.lastModifiedOn == null ? null : toIsoString(conversation.lastModifiedOn),
  end: conversation.end ?? null,
  analysis: conversation.analysis ?? null,
});

export const toVoiceHistoryRows = (
  messages: VoiceHistoryMessageInput[],
  conversationId: string,
): VoiceHistoryMessageRow[] =>
  messages.map((message, index) => ({
    id: message.id ?? `${conversationId}-${index}`,
    content: message.content,
    role: String(message.role),
    metadata: (message.metadata ?? null) as Record<string, unknown> | null,
    createdOn: toIsoString(message.createdOn),
  }));

export const toVoiceHistoryInput = (
  conversationInput: VoiceHistoryConversationInput,
  sessionInput: VoiceHistorySessionInput,
  messageInputs: VoiceHistoryMessageInput[],
): {
  conversation: VoiceHistoryConversation;
  session: VoiceHistorySession | null;
  rows: VoiceHistoryMessageRow[];
} => {
  const session = toVoiceHistorySession(sessionInput);
  const conversation = toVoiceHistoryConversation(conversationInput);
  const rows = toVoiceHistoryRows(messageInputs, conversation.id);
  return { conversation, session, rows };
};
