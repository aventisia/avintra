import { EmptyState, Skeleton, Switch } from "@avplatform/ui";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@avplatform/ui/breadcrumb";
import { buttonVariants } from "@avplatform/ui/buttons";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import { IconTile } from "@avplatform/ui/icon-tile";
import { MetaLine } from "@avplatform/ui/meta-line";
import { RecordEmpty, RecordSection } from "@avplatform/ui/record-sheet";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import { CpuIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { type ReactNode, useId } from "react";
import { Link, NavLink, Navigate, useNavigate, useParams } from "react-router-dom";

import { pluralize } from "@/utils/pluralize.util";

import {
  type ModelProviderDefinition,
  findModelProviderDefinition,
} from "../constants/model-provider-definitions";
import { MODEL_PROVIDERS_ROUTE } from "../constants/model-providers-route.constant";
import { useModelProviderEditor } from "../hooks/useModelProviderEditor.hook";
import { useModelProviderLeaveGuard } from "../hooks/useModelProviderLeaveGuard.hook";
import { ProviderLogo } from "./ProviderLogo";
import { ProviderModelsSection } from "./ProviderModelsSection";
import { ProviderSaveBar } from "./ProviderSaveBar";
import { ProviderStatusLabel } from "./ProviderStatusLabel";

const CREDENTIALS_ROUTE = "/tenant/credentials";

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

  const leaveToCards = () => {
    allowLeave();
    navigate(MODEL_PROVIDERS_ROUTE);
  };

  const { draft } = editor;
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
              htmlFor={hasNoCredentials ? undefined : credentialId}
              hint={
                hasNoCredentials ? (
                  `No credentials for ${provider.label} yet. Add one on the Credentials page.`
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
              {hasNoCredentials ? (
                <Link to={CREDENTIALS_ROUTE} className={buttonVariants({ variant: "outline" })}>
                  Go to Credentials
                </Link>
              ) : (
                <Select
                  value={draft.credentialName}
                  onValueChange={editor.selectCredential}
                  disabled={editor.isCredentialLoading}
                >
                  <SelectTrigger id={credentialId} className="w-full sm:w-72">
                    <SelectValue
                      placeholder={
                        editor.isCredentialLoading
                          ? "Loading credentials..."
                          : "Select a credential"
                      }
                    />
                  </SelectTrigger>
                  <SelectContent>
                    {editor.credentialOptions.map((option) => (
                      <SelectItem key={option.value} value={option.value}>
                        {option.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            </SettingRow>
          </div>
        </RecordSection>

        <RecordSection title="Models">
          {hasCredential ? (
            <ProviderModelsSection
              key={draft.credentialName}
              providerModels={editor.providerModels}
              isLoading={editor.isModelsLoading}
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
      <div className="ml-1 flex w-full items-center truncate text-lg font-medium text-ink">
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
      </div>

      <section className="rounded-lg bg-surface px-5 py-4 ring-1 ring-line">
        <div className="flex items-start gap-4">
          <ProviderLogo provider={provider} size="lg" isMuted={Boolean(draft?.isDisabled)} />
          <div className="min-w-0 flex-1 pt-0.5">
            <p className="font-mono text-label uppercase text-muted-foreground">Model provider</p>
            <h1 className="truncate text-title text-ink">{provider.label}</h1>
            {draft && (
              <MetaLine
                className="mt-2 text-[12px] text-muted-foreground"
                items={[
                  `${draft.enabledModelIds.length} ${pluralize(draft.enabledModelIds.length, "model")} enabled`,
                ]}
              />
            )}
          </div>
          {draft && <ProviderStatusLabel config={editor.config} asPill />}
        </div>
      </section>

      {renderBody()}
    </div>
  );
};

/**
 * One model provider's page under Tenant Admin > Models: whether the provider is on, its credential,
 * and the checklist of its models, all saved together. An unknown provider address returns to the
 * cards.
 */
export const ModelProviderPage = () => {
  const { provider: segment } = useParams();
  const provider = findModelProviderDefinition(segment);

  if (!provider) return <Navigate to={MODEL_PROVIDERS_ROUTE} replace />;

  return <ModelProviderEditor key={provider.value} provider={provider} />;
};
