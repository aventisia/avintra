import { Switch } from "@avplatform/ui";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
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
import {
  SEGMENTED_TABS_LIST_CLASS,
  SEGMENTED_TABS_TRIGGER_CLASS,
  Tabs,
  TabsList,
  TabsTrigger,
} from "@avplatform/ui/tabs";
import { Tooltip } from "@avplatform/ui/tooltip";
import { formatCapabilityLabel, toModelCapability } from "@avplatform/ui/utils";
import { CircleNotchIcon, MagnifyingGlassIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FormField } from "@/components/card-dialog/FormField";
import { StatusLine } from "@/components/card-dialog/StatusLine";
import { getSelectableTenantVaultCredentialOptions } from "@/features/02-configure/vault-credentials/apis/vault-credentials.apis";
import { TENANT_OPTIONS_QUERY_KEY } from "@/features/02-configure/vault-credentials/constants";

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
import {
  canonicalizeEnabledModels,
  canonicalizeModelIds,
  canonicalizeProviderModels,
} from "../utils/model-id.util";
import {
  type ModelView,
  applyModelsEnabled,
  listVisibleModels,
  orderPinnedFirst,
} from "../utils/model-list.util";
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
  const [modelSearch, setModelSearch] = useState("");
  const [modelView, setModelView] = useState<ModelView>("all");
  const [pinnedModelIds, setPinnedModelIds] = useState<string[]>([]);

  const resetState = () => {
    setStep("credential");
    setSelectedCredentialName("");
    setEnabledModelIds([]);
    setEnabledModels([]);
    setIsDisabled(false);
    setProviderModels([]);
    setModelSearch("");
    setModelView("all");
    setPinnedModelIds([]);
  };

  useEffect(() => {
    if (!isOpen || !provider) return;

    resetState();

    if (config) {
      const savedCredential = config.credentialName ?? config.credentialId ?? "";
      setSelectedCredentialName(savedCredential);
      const savedModelIds = canonicalizeModelIds(provider.value, config.enabledModelIds ?? []);
      setEnabledModelIds(savedModelIds);
      setPinnedModelIds(savedModelIds);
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

  // IMPORTANT NOTE: The provider name is sent lowercase; for ollama providers the selected
  // credential id is forwarded so the pipeline echoes it back on each returned model.
  const loadProviderModels = async (credentialName?: string) => {
    if (!provider) return;
    setIsProvidersLoading(true);
    setProviderModels([]);
    setModelSearch("");
    try {
      const modelsRes = await getLlmModelsV2(
        provider.value.toLowerCase(),
        undefined,
        credentialName ?? selectedCredentialName,
      );
      setProviderModels(canonicalizeProviderModels(provider.value, modelsRes?.models ?? []));
    } catch (err) {
      console.error("Failed to fetch models", err);
      toast.error("Failed to load models.");
    } finally {
      setIsProvidersLoading(false);
    }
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

  const setModelsEnabled = (models: LlmModelInfoDto[], enable: boolean) => {
    const next = applyModelsEnabled({ enabledModelIds, enabledModels }, models, enable);
    setEnabledModelIds(next.enabledModelIds);
    setEnabledModels(next.enabledModels);
  };

  const orderedModels = useMemo(
    () => orderPinnedFirst(providerModels, pinnedModelIds),
    [providerModels, pinnedModelIds],
  );

  const visibleModels = useMemo(
    () =>
      listVisibleModels({
        models: orderedModels,
        enabledModelIds,
        view: modelView,
        search: modelSearch,
      }),
    [orderedModels, enabledModelIds, modelView, modelSearch],
  );

  const isSaving = upsertMutation.isPending;
  const enabledCount = enabledModelIds.length;

  const credentialSelect = (
    <FormField htmlFor={credentialFieldId} label="Credential">
      <Select
        value={selectedCredentialName}
        onValueChange={(value) => setSelectedCredentialName(value)}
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
              : isProvidersLoading
                ? `${enabledCount} enabled`
                : `${enabledCount} enabled · ${providerModels.length} listed`}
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
          <div className="flex items-center justify-between gap-4 rounded-md bg-sunken/80 px-3.5 py-3 ring-1 ring-line">
            <label htmlFor={disabledId} className="min-w-0">
              <span className="block text-[13px] font-semibold text-ink">Disable provider</span>
              <span className="block text-[12px] text-muted-foreground">
                Turns the provider off everywhere; its credential and enabled models are kept.
              </span>
            </label>
            <Switch
              id={disabledId}
              checked={isDisabled}
              onCheckedChange={(checked) => setIsDisabled(checked)}
              size="sm"
            />
          </div>

          {credentialSelect}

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

              <div className="flex items-center justify-between gap-2">
                <Tabs value={modelView} onValueChange={(value) => setModelView(value as ModelView)}>
                  <TabsList className={SEGMENTED_TABS_LIST_CLASS}>
                    <TabsTrigger value="all" className={SEGMENTED_TABS_TRIGGER_CLASS}>
                      All
                    </TabsTrigger>
                    <TabsTrigger value="enabled" className={SEGMENTED_TABS_TRIGGER_CLASS}>
                      Enabled ({enabledCount})
                    </TabsTrigger>
                  </TabsList>
                </Tabs>
                <div className="flex items-center gap-1">
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label="Enable all shown models"
                    disabled={visibleModels.length === 0}
                    onClick={() => setModelsEnabled(visibleModels, true)}
                  >
                    Enable all
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label="Disable all shown models"
                    disabled={visibleModels.length === 0}
                    onClick={() => setModelsEnabled(visibleModels, false)}
                  >
                    Disable all
                  </Button>
                </div>
              </div>

              {visibleModels.length === 0 ? (
                <p className="py-8 text-center text-[13px] text-muted-foreground">
                  {modelView === "enabled" && !modelSearch.trim()
                    ? "No models are enabled yet."
                    : "No models match your search."}
                </p>
              ) : (
                <ul className="max-h-[320px] divide-y divide-line overflow-y-auto overscroll-contain rounded-md ring-1 ring-line">
                  {visibleModels.map((model) => {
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
                          onCheckedChange={(checked) => setModelsEnabled([model], checked)}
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
