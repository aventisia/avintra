import { EmptyState, Skeleton, Switch } from "@avplatform/ui";
import { Alert } from "@avplatform/ui/alert";
import { Badge } from "@avplatform/ui/badge";
import { RecordSection } from "@avplatform/ui/record-sheet";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import { TableCNHeading } from "@avplatform/ui/table-cn";
import { WarningCircleIcon } from "@phosphor-icons/react";
import { type ReactNode, useId } from "react";
import { NavLink } from "react-router-dom";

import { SaveChangesBar } from "@/components/save-changes-bar/SaveChangesBar";
import { SettingsRow } from "@/components/settings-row/SettingsRow";
import { MODEL_PROVIDERS_ROUTE } from "@/features/05-tenant-admin/model-providers";
import { useUnsavedChangesGuard } from "@/hooks/useUnsavedChangesGuard.hook";

import { useVoiceSettingsEditor } from "../hooks/useVoiceSettingsEditor.hook";
import {
  BROWSER_VOICE_CHOICE,
  PLATFORM_DICTATION_CHOICE,
  VoiceModelOption,
  getVoiceProviderLabel,
  parseVoiceModelChoice,
} from "../utils/tenant-voice-settings.util";

const INLINE_LINK_CLASS =
  "font-medium text-primary-text underline-offset-2 outline-none hover:underline focus-visible:underline";

type FixedVoiceOption = {
  value: string;
  label: string;
  description: string;
};

const DICTATION_FIXED_OPTIONS: FixedVoiceOption[] = [
  {
    value: PLATFORM_DICTATION_CHOICE,
    label: "Platform model",
    description: "Runs on Aventisia platform credits",
  },
];

const READ_ALOUD_FIXED_OPTIONS: FixedVoiceOption[] = [
  {
    value: BROWSER_VOICE_CHOICE,
    label: "Browser voice",
    description: "Uses the device's built-in voice",
  },
];

type VoiceModelSelectProps = {
  id: string;
  value: string;
  onValueChange: (value: string) => void;
  options: VoiceModelOption[];
  fixedOptions: FixedVoiceOption[];
  workspaceOptionsDisabled: boolean;
};

const VoiceModelSelect = ({
  id,
  value,
  onValueChange,
  options,
  fixedOptions,
  workspaceOptionsDisabled,
}: VoiceModelSelectProps) => {
  const selectedModel = options.find((option) => option.value === value);
  const selectedFixed = fixedOptions.find((option) => option.value === value);
  const selectedChoice = parseVoiceModelChoice(value);
  const fallbackModelLabel = selectedChoice
    ? `${getVoiceProviderLabel(selectedChoice.providerType)} · ${selectedChoice.modelId}`
    : null;

  return (
    <Select value={value} onValueChange={onValueChange}>
      <SelectTrigger id={id} className="w-full sm:w-80">
        <SelectValue placeholder="Select a model">
          {selectedFixed ? (
            selectedFixed.label
          ) : selectedModel ? (
            <span className="inline-flex min-w-0 items-center gap-2">
              <span className="truncate">
                {selectedModel.providerLabel} · {selectedModel.modelId}
              </span>
              {selectedModel.recommended && (
                <Badge variant="secondary" className="h-[18px] px-1.5 text-[9px]">
                  Recommended
                </Badge>
              )}
            </span>
          ) : (
            (fallbackModelLabel ?? "Select a model")
          )}
        </SelectValue>
      </SelectTrigger>
      <SelectContent matchTriggerWidth>
        {fixedOptions.map((option) => (
          <SelectItem
            key={option.value}
            value={option.value}
            description={option.description}
            textValue={option.label}
          >
            {option.label}
          </SelectItem>
        ))}
        {options.map((option) => (
          <SelectItem
            key={option.value}
            value={option.value}
            disabled={workspaceOptionsDisabled}
            description={option.providerLabel}
            textValue={`${option.providerLabel} ${option.modelId}`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <span className="truncate">{option.modelId}</span>
              {option.recommended && (
                <Badge variant="secondary" className="h-[18px] px-1.5 text-[9px]">
                  Recommended
                </Badge>
              )}
            </span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
};

/** Tenant Admin > Voice: whether Home chat offers Dictation and Read aloud and which speech models they use. */
export const VoiceSettings = () => {
  const editor = useVoiceSettingsEditor();
  useUnsavedChangesGuard(editor.isDirty);
  const fieldId = useId();
  const dictationEnabledId = `${fieldId}-dictation-enabled`;
  const dictationModelId = `${fieldId}-dictation-model`;
  const readAloudEnabledId = `${fieldId}-read-aloud-enabled`;
  const readAloudModelId = `${fieldId}-read-aloud-model`;

  const renderBody = (): ReactNode => {
    if (editor.isLoadError) {
      return (
        <EmptyState
          Icon={WarningCircleIcon}
          primaryMessage="Couldn't load voice settings"
          secondaryMessage="Refresh the page to try again."
          className="h-52"
        />
      );
    }
    if (editor.isLoading || !editor.draft) {
      return (
        <div className="space-y-4">
          <Skeleton className="h-36 w-full rounded-md" />
          <Skeleton className="h-36 w-full rounded-md" />
        </div>
      );
    }

    const { draft } = editor;

    return (
      <>
        <RecordSection title="Dictation">
          <div className="space-y-3">
            {editor.dictationWarning && (
              <Alert
                variant="warning"
                icon={WarningCircleIcon}
                title="Saved Dictation model is not in effect"
                description={editor.dictationWarning}
              />
            )}
            <div className="divide-y divide-line rounded-md border border-line bg-surface">
              <SettingsRow
                label="Enabled"
                htmlFor={dictationEnabledId}
                hint="Let workspace members dictate messages in Home chat with the Dictate button."
              >
                <Switch
                  id={dictationEnabledId}
                  aria-label="Dictation enabled"
                  checked={draft.dictationEnabled}
                  onCheckedChange={editor.setDictationEnabled}
                />
              </SettingsRow>
              <SettingsRow
                label="Speech-to-text model"
                htmlFor={dictationModelId}
                hint={
                  !editor.dictationModelsError && editor.dictationOptions.length === 0 ? (
                    <>
                      No speech-to-text models are enabled on{" "}
                      <NavLink to={MODEL_PROVIDERS_ROUTE} className={INLINE_LINK_CLASS}>
                        Models
                      </NavLink>{" "}
                      yet. The platform model is still available.
                    </>
                  ) : (
                    "The model Home chat transcribes with. Recommended models are marked."
                  )
                }
              >
                <div className="flex flex-col gap-1.5 sm:items-end">
                  <VoiceModelSelect
                    id={dictationModelId}
                    value={draft.dictationChoice}
                    onValueChange={editor.setDictationChoice}
                    options={editor.dictationOptions}
                    fixedOptions={DICTATION_FIXED_OPTIONS}
                    workspaceOptionsDisabled={editor.dictationModelsError}
                  />
                  {editor.dictationModelsError && (
                    <p
                      role="alert"
                      className="max-w-80 text-[12px] font-medium leading-snug text-bad sm:text-right"
                    >
                      Couldn't load speech-to-text models. Only the platform model can be chosen
                      right now.
                    </p>
                  )}
                </div>
              </SettingsRow>
            </div>
          </div>
        </RecordSection>

        <RecordSection title="Read aloud">
          <div className="space-y-3">
            {editor.readAloudWarning && (
              <Alert
                variant="warning"
                icon={WarningCircleIcon}
                title="Saved Read aloud model is not in effect"
                description={editor.readAloudWarning}
              />
            )}
            <div className="divide-y divide-line rounded-md border border-line bg-surface">
              <SettingsRow
                label="Enabled"
                htmlFor={readAloudEnabledId}
                hint="Let workspace members hear replies in Home chat with the Read aloud button."
              >
                <Switch
                  id={readAloudEnabledId}
                  aria-label="Read aloud enabled"
                  checked={draft.readAloudEnabled}
                  onCheckedChange={editor.setReadAloudEnabled}
                />
              </SettingsRow>
              <SettingsRow
                label="Text-to-speech model"
                htmlFor={readAloudModelId}
                hint={
                  !editor.readAloudModelsError && editor.readAloudOptions.length === 0 ? (
                    <>
                      No text-to-speech models are enabled on{" "}
                      <NavLink to={MODEL_PROVIDERS_ROUTE} className={INLINE_LINK_CLASS}>
                        Models
                      </NavLink>{" "}
                      yet. The browser voice is still available.
                    </>
                  ) : (
                    "The model Home chat reads replies with. Recommended models are marked."
                  )
                }
              >
                <div className="flex flex-col gap-1.5 sm:items-end">
                  <VoiceModelSelect
                    id={readAloudModelId}
                    value={draft.readAloudChoice}
                    onValueChange={editor.setReadAloudChoice}
                    options={editor.readAloudOptions}
                    fixedOptions={READ_ALOUD_FIXED_OPTIONS}
                    workspaceOptionsDisabled={editor.readAloudModelsError}
                  />
                  {editor.readAloudModelsError && (
                    <p
                      role="alert"
                      className="max-w-80 text-[12px] font-medium leading-snug text-bad sm:text-right"
                    >
                      Couldn't load text-to-speech models. Only the browser voice can be chosen
                      right now.
                    </p>
                  )}
                </div>
              </SettingsRow>
            </div>
          </div>
        </RecordSection>

        <SaveChangesBar
          isDirty={editor.isDirty}
          isSaving={editor.isSaving}
          canSave={editor.canSave}
          onSave={editor.save}
        />
      </>
    );
  };

  return (
    <div className="space-y-4 pb-4 pt-[17px]">
      <div className="min-w-0">
        <TableCNHeading heading="Voice" />
        <p className="mt-[5px] text-[13px] text-muted-foreground">
          Choose whether Home chat offers Dictation and Read aloud to your workspace, and which
          speech models they use.
        </p>
      </div>
      {renderBody()}
    </div>
  );
};
