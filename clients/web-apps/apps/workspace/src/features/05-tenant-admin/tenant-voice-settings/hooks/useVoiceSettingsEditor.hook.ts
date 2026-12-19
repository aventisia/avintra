import { ModelCapabilityEnum } from "@avplatform/ui/enums";
import { toast } from "@avplatform/ui/sonner";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import {
  type TenantEnabledModelDto,
  getEnabledModels,
} from "@/features/05-tenant-admin/model-providers";

import { getVoiceSettings, saveVoiceSettings } from "../apis/tenant-voice-settings.apis";
import { VOICE_SETTINGS_QUERY_KEY } from "../constants/tenant-voice-settings-query-key.constant";
import {
  VoiceSettingsDraft,
  buildVoiceDraft,
  buildVoiceModelOptions,
  buildVoiceSettingsUpdatePayload,
  isVoiceDraftDirty,
} from "../utils/tenant-voice-settings.util";

const NO_MODELS: TenantEnabledModelDto[] = [];

/**
 * Holds the Voice page's queries, saved and draft settings, and save mutation. The draft starts
 * from the effective settings once they have loaded and is not re-read afterwards, so a background
 * refresh never overwrites edits.
 */
export const useVoiceSettingsEditor = () => {
  const queryClient = useQueryClient();
  const tenantId = useUserSessionStore((state) => state.userSession?.tenantId ?? "");

  const settingsQuery = useQuery({
    queryKey: [...VOICE_SETTINGS_QUERY_KEY, tenantId],
    queryFn: getVoiceSettings,
    enabled: Boolean(tenantId),
    staleTime: 0,
    retry: false,
  });
  const sttModelsQuery = useQuery({
    queryKey: [...VOICE_SETTINGS_QUERY_KEY, "enabled-models", ModelCapabilityEnum.Stt, tenantId],
    queryFn: () => getEnabledModels(undefined, ModelCapabilityEnum.Stt),
    enabled: Boolean(tenantId),
    staleTime: 0,
    retry: false,
  });
  const ttsModelsQuery = useQuery({
    queryKey: [...VOICE_SETTINGS_QUERY_KEY, "enabled-models", ModelCapabilityEnum.Tts, tenantId],
    queryFn: () => getEnabledModels(undefined, ModelCapabilityEnum.Tts),
    enabled: Boolean(tenantId),
    staleTime: 0,
    retry: false,
  });

  const [saved, setSaved] = useState<VoiceSettingsDraft | null>(null);
  const [draft, setDraft] = useState<VoiceSettingsDraft | null>(null);

  useEffect(() => {
    if (!settingsQuery.data?.data || saved) return;
    const initial = buildVoiceDraft(settingsQuery.data.data);
    setSaved(initial);
    setDraft(initial);
  }, [settingsQuery.data, saved]);

  const dictationOptions = useMemo(
    () => buildVoiceModelOptions(sttModelsQuery.data?.data ?? NO_MODELS, ModelCapabilityEnum.Stt),
    [sttModelsQuery.data],
  );
  const readAloudOptions = useMemo(
    () => buildVoiceModelOptions(ttsModelsQuery.data?.data ?? NO_MODELS, ModelCapabilityEnum.Tts),
    [ttsModelsQuery.data],
  );

  const updateMutation = useMutation({
    mutationFn: saveVoiceSettings,
    onSuccess: (response) => {
      const next = buildVoiceDraft(response.data);
      setSaved(next);
      setDraft(next);
      queryClient.setQueryData([...VOICE_SETTINGS_QUERY_KEY, tenantId], response);
      toast.success("Voice settings saved.");
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });

  const updateDraft = (changes: Partial<VoiceSettingsDraft>) =>
    setDraft((current) => (current ? { ...current, ...changes } : current));

  const setDictationEnabled = (dictationEnabled: boolean) => updateDraft({ dictationEnabled });
  const setDictationChoice = (dictationChoice: string) =>
    setDraft((current) =>
      current && current.dictationChoice !== dictationChoice
        ? { ...current, dictationChoice, dictationSavedChoice: null }
        : current,
    );
  const setReadAloudEnabled = (readAloudEnabled: boolean) => updateDraft({ readAloudEnabled });
  const setReadAloudChoice = (readAloudChoice: string) =>
    setDraft((current) =>
      current && current.readAloudChoice !== readAloudChoice
        ? {
            ...current,
            readAloudChoice,
            readAloudSavedChoice: null,
            readAloudVoiceId: null,
            readAloudSavedVoiceId: null,
          }
        : current,
    );

  const payload = draft ? buildVoiceSettingsUpdatePayload(draft) : null;
  const save = () => {
    if (payload) updateMutation.mutate(payload);
  };

  return {
    draft,
    dictationOptions,
    readAloudOptions,
    dictationWarning: settingsQuery.data?.data.dictation.warning ?? null,
    readAloudWarning: settingsQuery.data?.data.readAloud.warning ?? null,
    dictationModelsError: sttModelsQuery.isError,
    readAloudModelsError: ttsModelsQuery.isError,
    isLoading:
      !tenantId || settingsQuery.isLoading || sttModelsQuery.isLoading || ttsModelsQuery.isLoading,
    isLoadError: settingsQuery.isError,
    isDirty: Boolean(saved && draft && isVoiceDraftDirty(saved, draft)),
    isSaving: updateMutation.isPending,
    canSave: Boolean(payload),
    setDictationEnabled,
    setDictationChoice,
    setReadAloudEnabled,
    setReadAloudChoice,
    save,
  };
};
