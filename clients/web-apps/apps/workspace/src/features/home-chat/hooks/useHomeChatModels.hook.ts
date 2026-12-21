import { useUserSessionStore } from "@avplatform/ui/stores";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { getProviderIconByType } from "@/features/05-tenant-admin/model-providers";
import {
  VOICE_SETTINGS_QUERY_KEY,
  getVoiceSettings,
} from "@/features/05-tenant-admin/tenant-voice-settings";
import { useCurrentSpaceStore } from "@/stores/current-space-store";

import { getHomeChatModels } from "../apis/home-chat-models.apis";
import { buildHomeChatModels, groupHomeChatModels } from "../utils/home-chat-models.util";

const HOME_CHAT_MODELS_QUERY_KEY = ["home-chat-models"] as const;

/** The speech-to-text model Home dictation runs on. */
export type HomeChatSpeechModel = {
  provider: string;
  modelId: string;
  credentialName: string | null;
};

/** Runs on platform credits when the tenant enables no speech-to-text model. */
const PLATFORM_SPEECH_MODEL: HomeChatSpeechModel = {
  provider: "elevenlabs",
  modelId: "scribe_v2",
  credentialName: null,
};

export { createHomeChatAgentModel } from "../utils/home-chat-models.util";
export type { HomeChatModelGroup } from "../utils/home-chat-models.util";

/**
 * Derives the Home composer's model options from the member-readable model list,
 * and reads the effective dictation settings every member can access.
 */
export const useHomeChatModels = () => {
  const tenantId = useUserSessionStore((state) => state.userSession?.tenantId ?? "");
  const spaceId = useCurrentSpaceStore((state) => state.currentSpace?.id ?? "");
  const modelsQuery = useQuery({
    queryKey: [...HOME_CHAT_MODELS_QUERY_KEY, "available", tenantId, spaceId],
    queryFn: getHomeChatModels,
    enabled: Boolean(tenantId),
    staleTime: 60_000,
  });
  const voiceQuery = useQuery({
    queryKey: [...VOICE_SETTINGS_QUERY_KEY, tenantId],
    queryFn: getVoiceSettings,
    enabled: Boolean(tenantId),
    retry: false,
    staleTime: 60_000,
  });

  const models = useMemo(
    () => buildHomeChatModels(modelsQuery.data?.data ?? [], getProviderIconByType),
    [modelsQuery.data],
  );

  const groups = useMemo(() => groupHomeChatModels(models), [models]);

  const dictation = voiceQuery.data?.data.dictation;
  const speechModel = useMemo<HomeChatSpeechModel>(() => {
    if (!dictation) return PLATFORM_SPEECH_MODEL;
    return {
      provider: dictation.provider || PLATFORM_SPEECH_MODEL.provider,
      modelId: dictation.modelId || PLATFORM_SPEECH_MODEL.modelId,
      credentialName: dictation.credentialName?.trim() || null,
    };
  }, [dictation]);
  // IMPORTANT NOTE: keep Dictate available while the setting loads or its request fails, as before the setting existed.
  const dictationEnabled = dictation?.enabled ?? true;

  return {
    models,
    groups,
    speechModel,
    dictationEnabled,
    hasUsableModel: models.length > 0,
    isLoading: modelsQuery.isLoading,
    isError: modelsQuery.isError,
    isSuccess: modelsQuery.isSuccess,
    refetch: modelsQuery.refetch,
  };
};
