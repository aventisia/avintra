import {
  VoiceCallDetail,
  normalizeVoiceHistory,
  toVoiceHistoryInput,
} from "@avplatform/assistant-chat";
import { useMemo, useRef } from "react";

import type { AdminConversationDto } from "../../dtos/conversations-table-dto";
import { useFetchConversationRecording } from "../../hooks/useFetchConversationRecording.hook";
import { isActiveVoiceConversation } from "../../utils/conversation-live.util";
import ConversationRecording from "./ConversationRecording";

const toCallRows = (data: AdminConversationDto) => [
  { label: "Agent", value: data.flowName ?? "Not recorded" },
  { label: "Version", value: data.versionNumber ? String(data.versionNumber) : "Not recorded" },
  { label: "User", value: `${data.firstName} ${data.lastName}`.trim() || "Not recorded" },
  { label: "Username", value: data.username || "Not recorded" },
  { label: "Conversation ID", value: data.id },
  { label: "Redactions", value: String(data.redactionAudit?.total ?? 0) },
  ...Object.entries(data.redactionAudit?.categories ?? {}).map(([name, count]) => ({
    label: `Redacted ${name}`,
    value: String(count),
  })),
];

export default function VoiceHistoryDetail({ data }: { data: AdminConversationDto }) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const recordingQuery = useFetchConversationRecording(
    data.id,
    data.channel,
    isActiveVoiceConversation(data) ? undefined : data.lastModifiedOn,
  );
  const { recording } = recordingQuery;

  const { view, session } = useMemo(() => {
    const input = toVoiceHistoryInput(
      {
        id: data.id,
        flowVersionId: data.flowVersionId,
        channel: data.channel,
        voiceSource: data.voiceSource,
        status: String(data.status),
        createdOn: data.createdOn ?? data.timestamp,
        lastModifiedOn: data.lastModifiedOn ?? data.timestamp,
        end: data.voiceEnd,
        analysis: data.voiceAnalysis,
      },
      data.voiceHistory ?? null,
      (data.messages ?? []).map((message) => ({
        id: message.id ?? `${data.id}-${String(message.createdOn)}`,
        content: message.content,
        role: String(message.role),
        metadata: (message.metadata ?? null) as Record<string, unknown> | null,
        createdOn: message.createdOn,
      })),
    );
    return {
      view: normalizeVoiceHistory(input.conversation, input.session, input.rows),
      session: input.session,
    };
  }, [data]);

  return (
    <VoiceCallDetail
      conversationId={data.id}
      view={view}
      session={session}
      callRows={toCallRows(data)}
      audioRef={audioRef}
      recordingStartedAt={recording?.kind === "playable" ? recording.startedAt : undefined}
      recording={
        <ConversationRecording
          audioRef={audioRef}
          query={recordingQuery}
          recordingStatus={data.recordingStatus}
        />
      }
    />
  );
}
