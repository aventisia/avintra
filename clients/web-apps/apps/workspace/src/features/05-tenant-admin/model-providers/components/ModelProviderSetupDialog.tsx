import { Switch } from "@avplatform/ui";
import { Badge } from "@avplatform/ui/badge";
import { CrudCreateButton } from "@avplatform/ui/crud-dialog";
import { crudDialogFieldClasses } from "@avplatform/ui/form";
import { FIELD_CONTAINER, cn } from "@avplatform/ui/lib";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import { toast } from "@avplatform/ui/sonner";
import { Tooltip } from "@avplatform/ui/tooltip";
import { formatCapabilityLabel, toModelCapability } from "@avplatform/ui/utils";
import { CircleNotchIcon, MagnifyingGlassIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useRef, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FormField } from "@/components/card-dialog/FormField";
import { StatusLine } from "@/components/card-dialog/StatusLine";
import { getSelectableTenantVaultCredentialOptions } from "@/features/02-configure/vault-credentials/apis/vault-credentials.apis";
import { TENANT_OPTIONS_QUERY_KEY } from "@/features/02-configure/vault-credentials/constants";
import { pluralize } from "@/utils/pluralize.util";

import { getLlmModelsV2, upsertModelProvider } from "../apis/model-provider-apis";
import {
  getProviderIcon,
  getVaultCredentialTypeForProvider,
} from "../constants/model-provider-definitions";
import { EnabledModelDto } from "../dtos/enabled-model.dto";
import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";
import { TenantModelProviderDto } from "../dtos/model-provider-dto";
import { MODEL_PROVIDERS_QUERY_KEY } from "../hooks/useFetchModelProviders";
import { useModelProviderDialogStore } from "../store/model-provider-dialog-store";
import { withEnabledModelRows } from "../utils/enabled-model-rows.util";
import {
  canonicalizeEnabledModels,
  canonicalizeModelIds,
  canonicalizeProviderModels,
} from "../utils/model-id.util";
import { toLoadModelsErrorMessage } from "../utils/model-load-error.util";
import { getSupportedModalities } from "../utils/supported-modalities.util";

type Step = "credential" | "models";

/**
 * Multi-step dialog for configuring a model provider.
 * Choose a vault credential, then toggle the models you want to enable.
 */
export const ModelProviderSetupDialog = () => {
  const { isOpen, closeDialog, provider, config } = useModelProviderDialogStore();
  const queryClient = useQueryClient();
  const fieldId = useId();
  const credentialFieldId = `${fieldId}-credential`;
  const disabledId = `${fieldId}-disabled`;

  const [step, setStep] = useState<Step>("credential");
  const [selectedCredentialName, setSelectedCredentialName] = useState<string>("");
  const [enabledModelIds, setEnabledModelIds] = useState<string[]>([]);
  const [enabledModels, setEnabledModels] = useState<EnabledModelDto[]>([]);
  const [isDisabled, setIsDisabled] = useState(false);

  const [providerModels, setProviderModels] = useState<LlmModelInfoDto[]>([]);
  const [isProvidersLoading, setIsProvidersLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [modelSearch, setModelSearch] = useState("");
  const latestLoadRef = useRef(0);

  const resetState = () => {
    latestLoadRef.current += 1;
    setStep("credential");
    setSelectedCredentialName("");
    setEnabledModelIds([]);
    setEnabledModels([]);
    setIsDisabled(false);
    setProviderModels([]);
    setLoadError(null);
    setModelSearch("");
  };

  useEffect(() => {
    if (!isOpen || !provider) return;

    resetState();

    if (config) {
      const savedCredential = config.credentialName ?? config.credentialId ?? "";
      setSelectedCredentialName(savedCredential);
      setEnabledModelIds(canonicalizeModelIds(provider.value, config.enabledModelIds ?? []));
      setEnabledModels(canonicalizeEnabledModels(provider.value, config.enabledModels ?? []));
      setIsDisabled(Boolean(config.isDisabled));
      setStep("models");
      void loadProviderModels(savedCredential);
    }
  }, [isOpen, provider, config]);

  const credentialType = provider ? getVaultCredentialTypeForProvider(provider.value) : "";
  const {
    data: tenantCredentialOptions,
    isLoading: isCredentialLoading,
    isError: isCredentialError,
  } = useQuery({
    queryKey: [...TENANT_OPTIONS_QUERY_KEY, credentialType],
    queryFn: () => getSelectableTenantVaultCredentialOptions(credentialType),
    enabled: isOpen && Boolean(credentialType),
    staleTime: 0,
    select: (res) => res?.data ?? [],
  });
  useEffect(() => {
    if (isCredentialError) toast.error("Failed to load credentials.");
  }, [isCredentialError]);

  const credentialOptions = useMemo(() => {
    const options = tenantCredentialOptions ?? [];
    const legacyName = config?.isLegacyCredential ? config.credentialName : null;
    if (!legacyName || options.some((option) => option.value === legacyName)) return options;
    return [...options, { value: legacyName, label: `${legacyName} (legacy)` }];
  }, [tenantCredentialOptions, config]);

  const handleClose = () => {
    closeDialog();
    resetState();
  };

  const upsertMutation = useMutation({
    mutationFn: (payload: TenantModelProviderDto) => upsertModelProvider(payload),
    onSuccess: () => {
      toast.success(`${provider?.label ?? "Provider"} configuration saved.`);
      queryClient.invalidateQueries({ queryKey: MODEL_PROVIDERS_QUERY_KEY });
      handleClose();
    },
    onError: () => toast.error("Failed to save provider configuration."),
  });

  // IMPORTANT NOTE: The provider name is sent lowercase. The selected credential name is forwarded
  // because the pipeline lists models live with it for OpenRouter and Ollama. A reload started by
  // picking another credential supersedes any request still in flight, so a late reply is dropped.
  const loadProviderModels = async (credentialName?: string) => {
    if (!provider) return;
    const loadId = ++latestLoadRef.current;
    setIsProvidersLoading(true);
    setProviderModels([]);
    setLoadError(null);
    setModelSearch("");
    try {
      const modelsRes = await getLlmModelsV2(
        provider.value.toLowerCase(),
        undefined,
        credentialName ?? selectedCredentialName,
      );
      if (loadId !== latestLoadRef.current) return;
      setProviderModels(canonicalizeProviderModels(provider.value, modelsRes?.models ?? []));
    } catch (err) {
      if (loadId !== latestLoadRef.current) return;
      console.error("Failed to fetch models", err);
      setLoadError(toLoadModelsErrorMessage(err));
    } finally {
      if (loadId === latestLoadRef.current) setIsProvidersLoading(false);
    }
  };

  const handleCredentialChange = (credentialName: string) => {
    setSelectedCredentialName(credentialName);
    if (step === "models") void loadProviderModels(credentialName);
  };

  const handleNext = () => {
    if (!selectedCredentialName) return;
    setStep("models");
    void loadProviderModels();
  };

  const handleSave = () => {
    if (!provider) return;

    // IMPORTANT NOTE: When the credential dropdown was not re-selected (e.g. the stored
    // credential is a GUID that does not match any name-based option after a provider was
    // disabled), fall back to the previously saved credential so a disabled provider can be re-enabled.
    const credentialName = selectedCredentialName || config?.credentialName || "";
    const credentialId = config?.credentialId ?? null;

    if (!credentialName && !credentialId) return;

    const enabledModelsToSave = enabledModelIds.map((modelId): EnabledModelDto => {
      const storedCapability = enabledModels.find((m) => m.modelId === modelId)?.capability;
      const catalogCapability = providerModels.find((m) => m.id === modelId)?.capability;
      return {
        modelId,
        capability: storedCapability ?? toModelCapability(catalogCapability),
      };
    });

    upsertMutation.mutate({
      providerType: provider.value,
      credentialName,
      credentialId,
      enabledModelIds,
      enabledModels: enabledModelsToSave,
      isDisabled,
    });
  };

  const toggleModel = (model: LlmModelInfoDto) => {
    const isEnabled = enabledModelIds.includes(model.id);
    setEnabledModelIds((prev) =>
      isEnabled ? prev.filter((m) => m !== model.id) : [...prev, model.id],
    );
    setEnabledModels((prev) =>
      isEnabled
        ? prev.filter((m) => m.modelId !== model.id)
        : [...prev, { modelId: model.id, capability: toModelCapability(model.capability) }],
    );
  };

  const savedEnabledModels = useMemo(() => {
    if (!provider || !config) return [];
    const stored = canonicalizeEnabledModels(provider.value, config.enabledModels ?? []);
    return canonicalizeModelIds(provider.value, config.enabledModelIds ?? []).map(
      (modelId): EnabledModelDto => ({
        modelId,
        capability: stored.find((m) => m.modelId === modelId)?.capability ?? null,
      }),
    );
  }, [provider, config]);

  const modelRows = useMemo(
    () => withEnabledModelRows(providerModels, savedEnabledModels),
    [providerModels, savedEnabledModels],
  );

  const modelSearchQuery = modelSearch.trim();

  const filteredModels = useMemo(() => {
    const query = modelSearchQuery.toLowerCase();
    return modelRows.filter((m) => {
      if (!query) return true;
      const capability = m.capability?.toLowerCase() ?? "";
      const capabilityLabel = formatCapabilityLabel(m.capability)?.toLowerCase() ?? "";
      return (
        m.id.toLowerCase().includes(query) ||
        capability.includes(query) ||
        capabilityLabel.includes(query)
      );
    });
  }, [modelRows, modelSearchQuery]);

  const isSaving = upsertMutation.isPending;
  const enabledCount = enabledModelIds.length;

  const credentialSelect = (
    <FormField htmlFor={credentialFieldId} label="Credential">
      <Select
        value={selectedCredentialName}
        onValueChange={handleCredentialChange}
        disabled={isCredentialLoading}
      >
        <SelectTrigger
          id={credentialFieldId}
          className={cn("w-full", crudDialogFieldClasses.selectTrigger)}
        >
          <SelectValue
            placeholder={
              step === "credential" && isCredentialLoading
                ? "Loading credentials..."
                : "Select credential"
            }
          />
        </SelectTrigger>
        <SelectContent>
          {credentialOptions.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <CrudCreateButton buttonText="Create credential" entity="tenantVaultCredential" />
    </FormField>
  );

  return (
    <CardDialog
      isOpen={isOpen}
      onClose={handleClose}
      isDismissLocked={isSaving}
      isOutsideClickLocked={Boolean(selectedCredentialName)}
      widthClassName="w-[min(38rem,calc(100vw-2rem))]"
      mark={
        <span className="inline-grid size-12 shrink-0 place-items-center rounded-lg bg-sunken ring-1 ring-inset ring-line">
          <img src={provider ? getProviderIcon(provider) : undefined} alt="" className="size-6" />
        </span>
      }
      eyebrow={config ? "Edit model provider" : "Set up model provider"}
      title={provider?.label}
      footer={
        <>
          <StatusLine tone={step === "models" && enabledCount > 0 ? "open" : "idle"}>
            {step === "credential"
              ? "Step 1 of 2 · Choose a credential"
              : `${enabledCount} ${pluralize(enabledCount, "model")} enabled`}
          </StatusLine>
          <div className="flex shrink-0 items-center gap-2">
            {step === "models" && (
              <CardDialogButton onClick={() => setStep("credential")} disabled={isSaving}>
                Back
              </CardDialogButton>
            )}
            <CardDialogButton onClick={handleClose} disabled={isSaving}>
              Cancel
            </CardDialogButton>
            {step === "credential" ? (
              <CardDialogButton
                variant="primary"
                onClick={handleNext}
                disabled={!selectedCredentialName}
              >
                Next
              </CardDialogButton>
            ) : (
              <CardDialogButton
                variant="primary"
                onClick={handleSave}
                disabled={isSaving || (!selectedCredentialName && !config?.credentialId)}
                isBusy={isSaving}
              >
                {isSaving ? "Saving" : "Save"}
              </CardDialogButton>
            )}
          </div>
        </>
      }
    >
      <p className="mb-4 text-[13px] leading-5 text-ink-2">
        {step === "credential"
          ? "Select the vault credential for this provider."
          : "Enable the models you want to use for this provider."}
      </p>

      {step === "credential" ? (
        credentialSelect
      ) : (
        <div className="space-y-4">
          {credentialSelect}

          <div className="flex items-center justify-between gap-4 rounded-md bg-sunken/80 px-3.5 py-3 ring-1 ring-line">
            <label htmlFor={disabledId} className="min-w-0">
              <span className="block text-[13px] font-semibold text-ink">Disable provider</span>
              <span className="block text-[12px] text-muted-foreground">
                Disabled providers will not be available to use.
              </span>
            </label>
            <Switch
              id={disabledId}
              checked={isDisabled}
              onCheckedChange={(checked) => setIsDisabled(checked)}
              size="sm"
            />
          </div>

          {isProvidersLoading ? (
            <div className="flex items-center justify-center gap-2 py-8 text-[13px] text-muted-foreground">
              <CircleNotchIcon className="size-4 animate-spin" />
              Loading models...
            </div>
          ) : (
            <>
              <div
                className={cn(
                  FIELD_CONTAINER,
                  "relative flex h-control-lg items-center bg-popover",
                )}
              >
                <MagnifyingGlassIcon className="pointer-events-none absolute left-3.5 size-4 text-muted-foreground" />
                <input
                  value={modelSearch}
                  onChange={(e) => setModelSearch(e.target.value)}
                  aria-label="Search models"
                  placeholder="Search by model or capability..."
                  className="h-full w-full bg-transparent pl-10 pr-3 text-[13.5px] text-ink outline-none placeholder:text-muted-foreground"
                />
              </div>

              {loadError && (
                <p role="alert" className="text-[13px] font-medium text-bad">
                  {loadError}
                </p>
              )}

              {filteredModels.length === 0 ? (
                !loadError && (
                  <p className="py-8 text-center text-[13px] text-muted-foreground">
                    {modelSearchQuery
                      ? "No models match your search."
                      : "No models available for this provider."}
                  </p>
                )
              ) : (
                <ul className="max-h-[320px] divide-y divide-line overflow-y-auto overscroll-contain rounded-md ring-1 ring-line">
                  {filteredModels.map((model) => {
                    const capabilityLabel = formatCapabilityLabel(model.capability);
                    const supportedModalities = getSupportedModalities(model);

                    const capabilityBadge = capabilityLabel ? (
                      <Badge variant="secondary">{capabilityLabel}</Badge>
                    ) : null;

                    return (
                      <li
                        key={model.id}
                        className="flex items-center justify-between gap-2 px-3.5 py-2.5"
                      >
                        <div className="flex min-w-0 items-center gap-2">
                          <span className="truncate text-[13px] text-ink">{model.id}</span>
                          {supportedModalities && capabilityBadge ? (
                            <Tooltip
                              content={`Supported modalities: ${supportedModalities.join(", ")}`}
                            >
                              <div className="inline-flex">{capabilityBadge}</div>
                            </Tooltip>
                          ) : (
                            capabilityBadge
                          )}
                        </div>
                        <Switch
                          aria-label={`Enable ${model.id}`}
                          checked={enabledModelIds.includes(model.id)}
                          onCheckedChange={() => toggleModel(model)}
                          size="sm"
                        />
                      </li>
                    );
                  })}
                </ul>
              )}
            </>
          )}
        </div>
      )}
    </CardDialog>
  );
};
