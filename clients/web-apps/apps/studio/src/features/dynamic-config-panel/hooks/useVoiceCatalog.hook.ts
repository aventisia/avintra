import { useUserSessionStore } from "@avplatform/ui/stores";
import { useQuery } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";
import { useShallow } from "zustand/react/shallow";

import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { listLanguages, listVoices } from "../apis/voice-catalog.apis";
import type { VoiceCatalogCapability } from "../dtos/voice-catalog.dto";
import type { VoiceOption } from "../types/voice-provider.type";
import { type VoiceCatalogError, parseVoiceCatalogError } from "../utils/voice-catalog-error.util";
import { findOfferedLanguage } from "../utils/voice-selection-reset.util";

export const VOICE_CATALOG_QUERY_KEY = ["voice-catalog"] as const;

type VoiceCatalogRequest = {
  provider?: string;
  model?: string;
  capability: VoiceCatalogCapability;
  credentialName?: string;
  language?: string;
  enabled?: boolean;
};

const EMPTY_LANGUAGES: VoiceOption[] = [];
const EMPTY_VOICES: VoiceOption[] = [];

export const useVoiceCatalog = ({
  provider,
  model,
  capability,
  credentialName,
  language,
  enabled = true,
}: VoiceCatalogRequest) => {
  const tenantId = useUserSessionStore(useShallow((state) => state.userSession?.tenantId ?? ""));
  const spaceId = useCurrentFlowStore((state) => state.currentFlow?.spaceId ?? "");
  const envType = useCurrentFlowStore((state) => (state.currentFlow?.isPublished ? "prod" : "dev"));
  const providerValue = provider?.trim() || undefined;
  const modelValue = model?.trim() || undefined;
  const credential = credentialName?.trim() || undefined;
  const selectedLanguage = language && language.trim() ? language : undefined;
  // IMPORTANT NOTE: realtime is BYOK-only in the worker, so its catalog must not
  // load the platform account before a credential is selected.
  const needsCredential =
    capability === "realtime" && Boolean(providerValue && modelValue) && !credential;
  const tenantMissing =
    enabled && !tenantId && Boolean(providerValue) && Boolean(modelValue) && !needsCredential;
  const isEnabled =
    enabled &&
    Boolean(tenantId) &&
    Boolean(providerValue) &&
    Boolean(modelValue) &&
    !needsCredential;
  const scopeKey = [
    ...VOICE_CATALOG_QUERY_KEY,
    tenantId,
    spaceId ?? "",
    envType,
    providerValue ?? "",
    modelValue ?? "",
    capability,
    credential ?? "",
  ] as const;
  const baseQuery = {
    provider: providerValue as string,
    model: modelValue as string,
    capability,
    credential_name: credential,
  };

  const languagesQuery = useQuery({
    queryKey: [...scopeKey, "languages"],
    queryFn: () => listLanguages(baseQuery),
    enabled: isEnabled,
    retry: false,
    staleTime: 60_000,
  });

  const languages = useMemo<VoiceOption[]>(() => {
    if (!isEnabled || !languagesQuery.data?.languages) return EMPTY_LANGUAGES;
    return languagesQuery.data.languages.map((entry) => ({
      label: entry.name,
      value: entry.id,
    }));
  }, [isEnabled, languagesQuery.data]);

  const offeredLanguage =
    isEnabled && selectedLanguage && languages.length > 0
      ? findOfferedLanguage(languages, selectedLanguage)
      : null;
  const isLanguageOffered = Boolean(offeredLanguage);
  const voicesEnabled = isEnabled && languagesQuery.isSuccess && Boolean(offeredLanguage);

  const voicesQuery = useQuery({
    queryKey: [...scopeKey, "voices", offeredLanguage ?? ""],
    queryFn: () =>
      listVoices({
        ...baseQuery,
        language: offeredLanguage as string,
      }),
    enabled: voicesEnabled,
    retry: false,
    staleTime: 60_000,
  });

  const voices = useMemo<VoiceOption[]>(() => {
    if (!voicesEnabled || !voicesQuery.data?.voices) return EMPTY_VOICES;
    return voicesQuery.data.voices.map((entry) => ({
      label: entry.name,
      value: entry.id,
      sample: entry.sample,
    }));
  }, [voicesEnabled, voicesQuery.data]);

  const languagesError: VoiceCatalogError | null = languagesQuery.isError
    ? parseVoiceCatalogError(languagesQuery.error)
    : null;
  const voicesError: VoiceCatalogError | null =
    voicesEnabled && voicesQuery.isError ? parseVoiceCatalogError(voicesQuery.error) : null;

  const { refetch: refetchLanguages } = languagesQuery;
  const { refetch: refetchVoices } = voicesQuery;
  const retryLanguages = useCallback(() => {
    void refetchLanguages();
  }, [refetchLanguages]);
  const retryVoices = useCallback(() => {
    void refetchVoices();
  }, [refetchVoices]);

  const languagesReady = isEnabled && languagesQuery.isSuccess;
  const voicesReady = voicesEnabled && voicesQuery.isSuccess;
  const isLanguagesLoading = isEnabled && languagesQuery.isLoading;
  const isVoicesLoading = voicesEnabled && voicesQuery.isLoading;

  const effectiveLanguage = offeredLanguage ?? selectedLanguage ?? "";

  return useMemo(
    () => ({
      languages,
      voices,
      selectedLanguage: effectiveLanguage,
      needsCredential,
      tenantMissing,
      isEnabled,
      isLanguageOffered,
      languagesReady,
      voicesReady,
      isLanguagesLoading,
      isVoicesLoading,
      languagesError,
      voicesError,
      retryLanguages,
      retryVoices,
    }),
    [
      languages,
      voices,
      effectiveLanguage,
      needsCredential,
      tenantMissing,
      isEnabled,
      isLanguageOffered,
      languagesReady,
      voicesReady,
      isLanguagesLoading,
      isVoicesLoading,
      languagesError,
      voicesError,
      retryLanguages,
      retryVoices,
    ],
  );
};
