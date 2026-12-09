import { modelDisplayName, modelSupportsEffort } from "@avplatform/chat";
import { ModelCapabilityEnum } from "@avplatform/ui/enums";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { ROLE_TA } from "@/constants/roles";
import {
  getModelProviders,
  getProviderIconByType,
} from "@/features/05-tenant-admin/model-providers";
import { useCurrentSpaceStore } from "@/stores/current-space-store";

import { getHomeChatModels } from "../apis/home-chat-models.apis";
import {
  PIPELINE_PROVIDERS,
  buildHomeChatModels,
  groupHomeChatModels,
  toModelId,
  type HomeChatModel,
} from "../utils/home-chat-models.util";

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

/** A provider group in the Home composer's model picker, shared with the agent picker's locked group. */
export type { HomeChatModelGroup } from "../utils/home-chat-models.util";

/** Builds the single model an agent chat shows and locks, from the agent's configured provider and model. */
export const createHomeChatAgentModel = (
  provider: string,
  rawModelId: string,
): HomeChatModel | null => {
  const pipelineProvider =
    PIPELINE_PROVIDERS[provider.trim().toLowerCase()] ?? provider.trim().toLowerCase();
  const modelId = toModelId(pipelineProvider, rawModelId);
  if (!modelId) return null;
  return {
    key: `${pipelineProvider}::${modelId}`,
    provider: pipelineProvider,
    providerLabel: pipelineProvider,
    modelId,
    label: modelDisplayName(modelId),
    supportsEffort: modelSupportsEffort(pipelineProvider, modelId),
    supportsWebSearch: false,
    usesPlatformCredits: true,
  };
};
/**
 * Derives the Home composer's model options from the member-readable model list,
 * keeping the admin provider list only for the dictation speech model.
 */
export const useHomeChatModels = () => {
  const tenantId = useUserSessionStore((state) => state.userSession?.tenantId ?? "");
  const spaceId = useCurrentSpaceStore((state) => state.currentSpace?.id ?? "");
  const isTenantAdmin = useUserSessionStore((state) =>
    Boolean(state.userSession?.userRoles?.includes(ROLE_TA)),
  );
  const modelsQuery = useQuery({
    queryKey: [...HOME_CHAT_MODELS_QUERY_KEY, "available", tenantId, spaceId],
    queryFn: getHomeChatModels,
    enabled: Boolean(tenantId),
    staleTime: 60_000,
  });
  const tenantQuery = useQuery({
    queryKey: [...HOME_CHAT_MODELS_QUERY_KEY, "tenant", tenantId],
    queryFn: getModelProviders,
    // IMPORTANT NOTE: the provider list is tenant-admin only; every other member falls back to the platform speech model.
    enabled: Boolean(tenantId) && isTenantAdmin,
    retry: false,
    staleTime: 60_000,
  });

  const models = useMemo(
    () => buildHomeChatModels(modelsQuery.data?.data ?? [], getProviderIconByType),
    [modelsQuery.data],
  );

  const groups = useMemo(() => groupHomeChatModels(models), [models]);

  const speechModel = useMemo<HomeChatSpeechModel>(() => {
    for (const provider of tenantQuery.data?.data ?? []) {
      const credentialName = provider.credentialName?.trim() || null;
      const model = provider.enabledModels?.find(
        ({ capability }) => capability === ModelCapabilityEnum.Stt,
      );
      if (provider.isDisabled || !model || !credentialName) continue;
      const providerName = provider.providerType.trim().toLowerCase();
      const pipelineProvider = PIPELINE_PROVIDERS[providerName] ?? providerName;
      return {
        provider: pipelineProvider,
        modelId: toModelId(pipelineProvider, model.modelId),
        credentialName,
      };
    }
    return PLATFORM_SPEECH_MODEL;
  }, [tenantQuery.data]);

  return {
    models,
    groups,
    speechModel,
    hasUsableModel: models.length > 0,
    isLoading: modelsQuery.isLoading,
    isError: modelsQuery.isError,
    isSuccess: modelsQuery.isSuccess,
    refetch: modelsQuery.refetch,
  };
};
