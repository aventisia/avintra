import { toast } from "@avplatform/ui/sonner";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";

import { getSelectableTenantVaultCredentialOptions } from "@/features/02-configure/vault-credentials/apis/vault-credentials.apis";
import { TENANT_OPTIONS_QUERY_KEY } from "@/features/02-configure/vault-credentials/constants";

import { getLlmModelsV2, upsertModelProvider } from "../apis/model-provider-apis";
import {
  type ModelProviderDefinition,
  getVaultCredentialTypeForProvider,
} from "../constants/model-provider-definitions";
import { LlmModelInfoDto, LlmModelsResponseDto } from "../dtos/llm-provider-v2-dto";
import { TenantModelProviderDto } from "../dtos/model-provider-dto";
import { canonicalizeProviderModels } from "../utils/model-id.util";
import { applyModelsEnabled } from "../utils/model-list.util";
import { toLoadModelsErrorMessage } from "../utils/model-load-error.util";
import {
  type ProviderDraft,
  buildProviderDraft,
  buildProviderSavePayload,
  isProviderDraftDirty,
} from "../utils/model-provider-draft.util";
import { MODEL_PROVIDERS_QUERY_KEY, useFetchModelProviders } from "./useFetchModelProviders";

const NO_MODELS: LlmModelInfoDto[] = [];
const NO_IDS: string[] = [];

/**
 * Custom hook holding one provider page's draft: the chosen credential, enabled models, and
 * disabled switch, the models the credential offers, and the save. The draft starts from the stored
 * configuration once it has loaded and is not re-read afterwards, so a background refresh never
 * overwrites edits.
 */
export const useModelProviderEditor = (provider: ModelProviderDefinition, onSaved: () => void) => {
  const queryClient = useQueryClient();
  const providersQuery = useFetchModelProviders();
  const config = providersQuery.data?.data.find((p) => p.providerType === provider.value);

  const [saved, setSaved] = useState<ProviderDraft | null>(null);
  const [draft, setDraft] = useState<ProviderDraft | null>(null);

  useEffect(() => {
    if (!providersQuery.data || saved) return;
    const initial = buildProviderDraft(provider.value, config);
    setSaved(initial);
    setDraft(initial);
  }, [providersQuery.data, saved, config, provider.value]);

  const credentialType = getVaultCredentialTypeForProvider(provider.value);
  const credentialsQuery = useQuery({
    queryKey: [...TENANT_OPTIONS_QUERY_KEY, credentialType],
    queryFn: () => getSelectableTenantVaultCredentialOptions(credentialType),
    enabled: Boolean(credentialType),
    staleTime: 0,
    select: (res) => res?.data ?? [],
  });
  useEffect(() => {
    if (credentialsQuery.isError) toast.error("Failed to load credentials.");
  }, [credentialsQuery.isError]);

  const credentialOptions = useMemo(() => {
    const options = credentialsQuery.data ?? [];
    const legacyName = config?.isLegacyCredential ? config.credentialName : null;
    if (!legacyName || options.some((option) => option.value === legacyName)) return options;
    return [...options, { value: legacyName, label: `${legacyName} (legacy)` }];
  }, [credentialsQuery.data, config]);

  const { refetch: refetchCredentials } = credentialsQuery;
  const refreshCredentials = useCallback(() => {
    void refetchCredentials();
  }, [refetchCredentials]);

  // IMPORTANT NOTE: The provider name is sent lowercase; for ollama providers the selected
  // credential id is forwarded so the pipeline echoes it back on each returned model.
  const credentialName = draft?.credentialName ?? "";
  const selectModels = useCallback(
    (response: LlmModelsResponseDto) =>
      canonicalizeProviderModels(provider.value, response?.models ?? []),
    [provider.value],
  );
  const modelsQuery = useQuery({
    queryKey: ["llm-models-v2", provider.value.toLowerCase(), undefined, credentialName],
    queryFn: () => getLlmModelsV2(provider.value.toLowerCase(), undefined, credentialName),
    enabled: Boolean(credentialName),
    select: selectModels,
  });

  const upsertMutation = useMutation({
    mutationFn: (payload: TenantModelProviderDto) => upsertModelProvider(payload),
    onSuccess: async () => {
      toast.success(`${provider.label} configuration saved.`);
      await queryClient.invalidateQueries({ queryKey: MODEL_PROVIDERS_QUERY_KEY });
      onSaved();
    },
    onError: () => toast.error("Failed to save provider configuration."),
  });

  const providerModels = modelsQuery.data ?? NO_MODELS;

  const updateDraft = (changes: Partial<ProviderDraft>) =>
    setDraft((current) => (current ? { ...current, ...changes } : current));

  const setModelsEnabled = useCallback(
    (models: LlmModelInfoDto[], enable: boolean) =>
      setDraft((current) =>
        current ? { ...current, ...applyModelsEnabled(current, models, enable) } : current,
      ),
    [],
  );

  const save = () => {
    if (!draft) return;
    const payload = buildProviderSavePayload({
      providerType: provider.value,
      config,
      draft,
      providerModels,
    });
    if (payload) upsertMutation.mutate(payload);
  };

  return {
    config,
    draft,
    isLoadError: providersQuery.isError,
    isDirty: Boolean(saved && draft && isProviderDraftDirty(saved, draft)),
    pinnedModelIds: saved?.enabledModelIds ?? NO_IDS,
    credentialType,
    credentialOptions,
    refreshCredentials,
    isCredentialLoading: credentialsQuery.isLoading,
    isCredentialError: credentialsQuery.isError,
    providerModels,
    isModelsLoading: modelsQuery.isLoading,
    modelsLoadError: modelsQuery.isError ? toLoadModelsErrorMessage(modelsQuery.error) : null,
    isSaving: upsertMutation.isPending,
    canSave: Boolean(draft?.credentialName || config?.credentialName || config?.credentialId),
    selectCredential: (name: string) => updateDraft({ credentialName: name }),
    setDisabled: (isDisabled: boolean) => updateDraft({ isDisabled }),
    setModelsEnabled,
    save,
  };
};
