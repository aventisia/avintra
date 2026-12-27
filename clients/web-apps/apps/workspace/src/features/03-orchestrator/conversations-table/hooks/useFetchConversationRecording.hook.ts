import { isVoiceCallSettling } from "@avplatform/assistant-chat";
import type { IHttpResponse } from "@avplatform/ui/dtos";
import { useQuery } from "@tanstack/react-query";

import { getConversationRecording } from "../apis/voice-recording.apis";
import type { VoiceRecordingDto } from "../dtos/voice-recording.dto";
import { ConversationChannelEnum } from "../enums/conversation-channel.enum";
import {
  type ConversationRecordingState,
  toConversationRecording,
  toConversationRecordingError,
} from "../utils/conversation-recording.util";

const RECORDING_QUERY_KEY = "conversation-recording";
const RECORDING_URL_MAX_STALE_MS = 4 * 60_000;
const RECORDING_URL_STALE_MARGIN_MS = 30_000;
const RECORDING_POLL_MS = 10_000;
const RECORDING_MAX_POLLS = 42;

/**
 * Fetches the playable recording for one admin-viewed voice conversation.
 * @returns The recording state with loading and refetch controls.
 */
export const useFetchConversationRecording = (
  conversationId: string | undefined,
  channel: ConversationChannelEnum | undefined,
  endedOn?: string,
) => {
  const query = useQuery({
    queryKey: [RECORDING_QUERY_KEY, conversationId],
    queryFn: async (context): Promise<ConversationRecordingState> => {
      if (!conversationId) return { kind: "none" };
      try {
        const response: IHttpResponse<VoiceRecordingDto | null> =
          await getConversationRecording(conversationId);
        return toConversationRecording(response.data);
      } catch (error) {
        return toConversationRecordingError(
          error,
          (context.client.getQueryState(context.queryKey)?.dataUpdateCount ?? 0) >=
            RECORDING_MAX_POLLS - 1,
        );
      }
    },
    enabled: Boolean(conversationId) && channel === ConversationChannelEnum.Voice,
    retry: false,
    staleTime: (query) => {
      const data = query.state.data;
      if (data?.kind !== "playable") return 0;
      return Math.max(
        0,
        Math.min(data.expiresIn * 1000 - RECORDING_URL_STALE_MARGIN_MS, RECORDING_URL_MAX_STALE_MS),
      );
    },
    refetchInterval: (query) => {
      const kind = query.state.data?.kind;
      return kind === "pending" || (kind === "none" && isVoiceCallSettling(endedOn))
        ? RECORDING_POLL_MS
        : false;
    },
    refetchOnWindowFocus: false,
  });

  return {
    recording: query.data,
    isLoading: query.isLoading,
    isError: query.isError,
    isFetching: query.isFetching,
    refetch: query.refetch,
  };
};
