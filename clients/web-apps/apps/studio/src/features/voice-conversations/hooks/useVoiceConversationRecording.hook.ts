import { isVoiceCallSettling } from "@avplatform/assistant-chat";
import { useQuery } from "@tanstack/react-query";
import { isAxiosError } from "axios";

import { getRecording } from "../apis/voice-conversations.apis";

export type VoiceRecordingState =
  | { kind: "playable"; url: string; startedAt?: string; expiresIn: number }
  | { kind: "pending" }
  | { kind: "none" };

const RECORDING_QUERY_KEY = "voice-recording";
const RECORDING_URL_MAX_STALE_MS = 4 * 60_000;
const RECORDING_URL_STALE_MARGIN_MS = 30_000;
const RECORDING_POLL_MS = 10_000;
const RECORDING_MAX_POLLS = 42;

const isStillProcessing = (error: unknown): boolean =>
  isAxiosError(error) && error.response?.status === 409;

const isMissing = (error: unknown): boolean =>
  isAxiosError(error) && error.response?.status === 404;

const toRecordingState = async (
  conversationId: string,
  gaveUpPolling: boolean,
): Promise<VoiceRecordingState> => {
  try {
    const response = await getRecording(conversationId);
    const recording = response.data;
    if (!recording?.url) return { kind: "none" };
    return {
      kind: "playable",
      url: recording.url,
      startedAt: recording.startedAt ?? undefined,
      expiresIn: recording.expiresIn,
    };
  } catch (error) {
    if (isMissing(error)) return { kind: "none" };
    if (!isStillProcessing(error)) throw error;
    return gaveUpPolling ? { kind: "none" } : { kind: "pending" };
  }
};

/**
 * The selected call's playable recording. A recording still being redacted reads as pending and is
 * polled until it is ready or the poll budget runs out; one missing just after `endedOn` is retried.
 */
export const useVoiceConversationRecording = (
  conversationId: string | undefined,
  endedOn?: string | null,
) =>
  useQuery({
    queryKey: [RECORDING_QUERY_KEY, conversationId],
    queryFn: (context) => {
      if (!conversationId) return { kind: "none" } as VoiceRecordingState;
      return toRecordingState(
        conversationId,
        (context.client.getQueryState(context.queryKey)?.dataUpdateCount ?? 0) >=
          RECORDING_MAX_POLLS - 1,
      );
    },
    enabled: Boolean(conversationId),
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
