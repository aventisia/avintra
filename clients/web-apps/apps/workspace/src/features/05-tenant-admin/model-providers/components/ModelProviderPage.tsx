import { EmptyState, Skeleton, Switch } from "@avplatform/ui";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@avplatform/ui/breadcrumb";
import { CredentialPicker } from "@avplatform/ui/credential-picker";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import { IconTile } from "@avplatform/ui/icon-tile";
import { RecordEmpty, RecordSection } from "@avplatform/ui/record-sheet";
import { CpuIcon, KeyIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { type ReactNode, useId } from "react";
import { NavLink, Navigate, useNavigate, useParams } from "react-router-dom";

import { BrandIcon } from "@/components/brand-icon/BrandIcon";
import { useCreateVaultCredential } from "@/features/02-configure/vault-credentials";
import { getVaultCredentialAppIcon } from "@/features/02-configure/vault-credentials/vault-credential-config/constants/vault-credential-app-icon-mapper.constant";

import {
  type ModelProviderDefinition,
  findModelProviderDefinition,
} from "../constants/model-provider-definitions";
import { MODEL_PROVIDERS_ROUTE } from "../constants/model-providers-route.constant";
import { useModelProviderEditor } from "../hooks/useModelProviderEditor.hook";
import { useModelProviderLeaveGuard } from "../hooks/useModelProviderLeaveGuard.hook";
import { ProviderHero } from "./ProviderHero";
import { ProviderModelsSection } from "./ProviderModelsSection";
import { ProviderSaveBar } from "./ProviderSaveBar";

const CREDENTIALS_ROUTE = "/tenant/credentials";
const TENANT_CREDENTIAL_TARGET = {
  entity: "tenantVaultCredential",
  path: "tenant/credentials",
};

const INLINE_LINK_CLASS =
  "font-medium text-primary-text underline-offset-2 outline-none hover:underline focus-visible:underline";

const SETTING_LABEL_CLASS = "block text-[13px] font-semibold text-ink";

type SettingRowProps = {
  label: string;
  htmlFor?: string;
  hint: ReactNode;
  children: ReactNode;
};

const SettingRow = ({ label, htmlFor, hint, children }: SettingRowProps) => (
  <div className="flex flex-col gap-3 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
    <div className="min-w-0">
      {htmlFor ? (
        <label htmlFor={htmlFor} className={SETTING_LABEL_CLASS}>
          {label}
        </label>
      ) : (
        <p className={SETTING_LABEL_CLASS}>{label}</p>
      )}
      <p className="mt-0.5 text-hint text-muted-foreground">{hint}</p>
    </div>
    <div className="shrink-0">{children}</div>
  </div>
);

const ModelProviderEditor = ({ provider }: { provider: ModelProviderDefinition }) => {
  useDocumentTitle(`${provider.label} - Models`);
  const navigate = useNavigate();
  const fieldId = useId();
  const enabledId = `${fieldId}-enabled`;
  const credentialId = `${fieldId}-credential`;

  const editor = useModelProviderEditor(provider, () => leaveToCards());
  const { allowLeave } = useModelProviderLeaveGuard(editor.isDirty);
  const { createVaultCredential } = useCreateVaultCredential(TENANT_CREDENTIAL_TARGET);

  const leaveToCards = () => {
    allowLeave();
    navigate(MODEL_PROVIDERS_ROUTE);
  };

  const { draft } = editor;
  const credentialIconPath = getVaultCredentialAppIcon(editor.credentialType);
  const credentialIcon = credentialIconPath ? (
    <BrandIcon iconPath={credentialIconPath} className="size-4 shrink-0 dark:p-0.5" />
  ) : (
    <KeyIcon className="size-4 shrink-0 text-muted-foreground" />
  );
  const hasNoCredentials =
    !editor.isCredentialLoading &&
    !editor.isCredentialError &&
    editor.credentialOptions.length === 0;
  const hasCredential = Boolean(draft?.credentialName) && !hasNoCredentials;

  const renderBody = () => {
    if (editor.isLoadError) {
      return (
        <EmptyState
          Icon={WarningCircleIcon}
          primaryMessage={`Couldn't load the ${provider.label} settings`}
          secondaryMessage="Refresh the page to try again."
          className="h-52"
        />
      );
    }
    if (!draft) {
      return (
        <div className="space-y-6">
          <Skeleton className="h-[136px] w-full rounded-md" />
          <Skeleton className="h-72 w-full rounded-md" />
        </div>
      );
    }

    return (
      <>
        <RecordSection title="Connection">
          <div className="divide-y divide-line rounded-md border border-line bg-surface">
            <SettingRow
              label="Enabled"
              htmlFor={enabledId}
              hint={
                draft.isDisabled
                  ? "Nothing can use this provider's models. Its credential and model choices are kept."
                  : "Chat, agents and flows can use the models enabled below."
              }
            >
              <Switch
                id={enabledId}
                checked={!draft.isDisabled}
                onCheckedChange={(isOn) => editor.setDisabled(!isOn)}
              />
            </SettingRow>

            <SettingRow
              label="Credential"
              htmlFor={credentialId}
              hint={
                hasNoCredentials ? (
                  `No credentials for ${provider.label} yet. Create one from the picker.`
                ) : (
                  <>
                    The key used to list and call {provider.label} models.{" "}
                    <NavLink to={CREDENTIALS_ROUTE} className={INLINE_LINK_CLASS}>
                      Manage credentials
                    </NavLink>
                  </>
                )
              }
            >
              <CredentialPicker
                id={credentialId}
                value={draft.credentialName}
                onValueChange={editor.selectCredential}
                options={editor.credentialOptions}
                onCreate={() => createVaultCredential(editor.credentialType)}
                onRefresh={editor.refreshCredentials}
                isLoading={editor.isCredentialLoading}
                placeholder={
                  editor.isCredentialLoading ? "Loading credentials..." : "Select a credential"
                }
                ariaLabel="Credential"
                optionIcon={credentialIcon}
                size="base"
                className="sm:w-72"
              />
            </SettingRow>
          </div>
        </RecordSection>

        <RecordSection title="Models">
          {hasCredential ? (
            <ProviderModelsSection
              key={draft.credentialName}
              providerModels={editor.providerModels}
              isLoading={editor.isModelsLoading}
              loadError={editor.modelsLoadError}
              enabledModelIds={draft.enabledModelIds}
              pinnedModelIds={editor.pinnedModelIds}
              onSetModelsEnabled={editor.setModelsEnabled}
            />
          ) : (
            <RecordEmpty mark={<IconTile Icon={CpuIcon} size="sm" />}>
              {hasNoCredentials
                ? `Add a ${provider.label} credential to see its models.`
                : "Choose a credential to see the models it offers."}
            </RecordEmpty>
          )}
        </RecordSection>

        <ProviderSaveBar
          isDirty={editor.isDirty}
          isSaving={editor.isSaving}
          canSave={editor.canSave}
          summary={
            hasCredential
              ? {
                  enabledCount: draft.enabledModelIds.length,
                  availableCount: editor.isModelsLoading ? undefined : editor.providerModels.length,
                }
              : undefined
          }
          onSave={editor.save}
        />
      </>
    );
  };

  return (
    <div className="space-y-4 pb-4 pt-[17px]">
      <h2 className="ml-1 flex w-full items-center truncate text-lg font-medium text-ink">
        <Breadcrumb>
          <BreadcrumbList>
            <BreadcrumbItem>
              <BreadcrumbLink asChild>
                <NavLink to={MODEL_PROVIDERS_ROUTE}>Models</NavLink>
              </BreadcrumbLink>
            </BreadcrumbItem>
            <BreadcrumbSeparator />
            <BreadcrumbItem>
              <BreadcrumbPage className="max-w-64 truncate">{provider.label}</BreadcrumbPage>
            </BreadcrumbItem>
          </BreadcrumbList>
        </Breadcrumb>
      </h2>

      <ProviderHero
        provider={provider}
        config={editor.config}
        enabledCount={draft?.enabledModelIds.length}
        availableCount={
          hasCredential && !editor.isModelsLoading ? editor.providerModels.length : undefined
        }
        isLoading={!draft}
        isMuted={Boolean(draft?.isDisabled)}
      />

      {renderBody()}
    </div>
  );
};

/**
 * One model provider's page under Tenant Admin > Models: whether the provider is on, its credential,
 * and a table of its models, all saved together. An unknown provider address returns to the
 * cards.
 */
export const ModelProviderPage = () => {
  const { provider: segment } = useParams();
  const provider = findModelProviderDefinition(segment);

  if (!provider) return <Navigate to={MODEL_PROVIDERS_ROUTE} replace />;

  return <ModelProviderEditor key={provider.value} provider={provider} />;
};
