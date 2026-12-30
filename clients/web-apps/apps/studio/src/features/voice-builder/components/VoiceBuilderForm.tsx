import { EmptyState, LoadingSpinner } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { Form } from "@avplatform/ui/form";
import { Tabs } from "@avplatform/ui/tabs";
import { WarningIcon } from "@phosphor-icons/react";
import { useEffect, useMemo } from "react";
import { useWatch } from "react-hook-form";

import {
  ConfigPanelAutosizeTextareaField,
  ModelConfigField,
  RenderField,
  ToolsConfigField,
  stableStringify,
  useDefineDCPForm,
} from "@/features/dynamic-config-panel";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import { useVoiceBuilderStore } from "../stores/voice-builder.store";
import type { VoiceBuilderSectionId, VoiceEngineMode } from "../types/voice-builder.type";
import {
  getPendingVoiceChecks,
  getVoiceReadiness,
  resetInactiveEngineModels,
  syncEscalationRules,
} from "../utils/voice-builder.util";
import { syncManagerAgents } from "../utils/voice-handover.util";
import { VoiceAnalysisSection } from "./VoiceAnalysisSection";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceContextSection } from "./VoiceContextSection";
import { VoiceEngineSection } from "./VoiceEngineSection";
import { VoiceHandoverSection } from "./VoiceHandoverSection";
import { VoicePrivacySection } from "./VoicePrivacySection";
import { VoicePromptSection } from "./VoicePromptSection";
import { VoiceSectionTabs } from "./VoiceSectionTabs";
import { VoiceTabHeading } from "./VoiceTabHeading";

/** Voice agent settings in tabs like the node config panel, bound to the saved voice node through the node config form. */
export const VoiceBuilderForm = ({
  onRetry,
  readOnly = false,
}: {
  onRetry: () => void;
  readOnly?: boolean;
}) => {
  // IMPORTANT NOTE: both engines share one saved node, so a save empties the engine that is not
  // selected to keep one set of provider, model, and credential; its voice stays for later.
  const { form, watch, flushNow, nodeConfig, isFormReady, isLoading, hasLoadError } =
    useDefineDCPForm({
      // IMPORTANT NOTE: the legacy single-destination escalation key and the legacy
      // single-manager key must stay in step with their arrays on every commit so a
      // rollback to the previous release still reads a valid config.
      beforeFlush: (next) => {
        syncEscalationRules(next);
        syncManagerAgents(next);
        return resetInactiveEngineModels(next);
      },
      readOnly,
    });

  const activeSection = useVoiceBuilderStore((state) => state.activeSection);
  const setActiveSection = useVoiceBuilderStore((state) => state.setActiveSection);
  const values = watch();
  const readiness = getVoiceReadiness(values);
  const engineMode = (values[VOICE_FIELDS.engineMode] as VoiceEngineMode | undefined) ?? "pipeline";
  const activeVoiceConfigName =
    engineMode === "realtime" ? VOICE_FIELDS.realtimeVoiceConfig : VOICE_FIELDS.pipelineVoiceConfig;
  const activeVoiceConfig = useWatch({ control: form.control, name: activeVoiceConfigName });
  const callRecording =
    useWatch({ control: form.control, name: VOICE_FIELDS.callRecording }) === true;
  const callRecordingConsentRequired =
    useWatch({ control: form.control, name: VOICE_FIELDS.callRecordingConsentRequired }) ?? true;

  const setPendingChecks = useVoiceBuilderStore((state) => state.setPendingChecks);
  const setCallRecording = useVoiceBuilderStore((state) => state.setCallRecording);
  const setCallRecordingConsentRequired = useVoiceBuilderStore(
    (state) => state.setCallRecordingConsentRequired,
  );
  const bumpConfigRevision = useVoiceBuilderStore((state) => state.bumpConfigRevision);
  const resetVoiceBuilder = useVoiceBuilderStore((state) => state.reset);
  const pendingKey = isFormReady
    ? readiness
        .filter((check) => !check.isReady)
        .map((check) => `${check.section}:${check.hint}`)
        .join("|")
    : null;

  useEffect(() => resetVoiceBuilder, [resetVoiceBuilder]);

  useEffect(() => setCallRecording(callRecording), [callRecording, setCallRecording]);

  useEffect(
    () => setCallRecordingConsentRequired(callRecordingConsentRequired),
    [callRecordingConsentRequired, setCallRecordingConsentRequired],
  );

  useEffect(() => {
    if (pendingKey === null) return;
    setPendingChecks(getPendingVoiceChecks(form.getValues()));
  }, [form, pendingKey, setPendingChecks]);

  useEffect(() => {
    const subscription = watch(() => bumpConfigRevision());
    return () => subscription.unsubscribe();
  }, [watch, bumpConfigRevision]);

  // IMPORTANT NOTE: the runtime reads one voice setting for both engines, so the active
  // engine's choice is mirrored there while each engine keeps its own saved copy.
  useEffect(() => {
    if (readOnly || !isFormReady || !activeVoiceConfig) return;
    const shared = form.getValues(VOICE_FIELDS.voiceConfig);
    if (stableStringify(shared) === stableStringify(activeVoiceConfig)) return;
    form.setValue(VOICE_FIELDS.voiceConfig, { ...activeVoiceConfig }, { shouldDirty: false });
  }, [activeVoiceConfig, form, isFormReady, readOnly]);

  const fieldsByName = useMemo(
    () => new Map(nodeConfig.fields.map((field) => [field.name, field])),
    [nodeConfig.fields],
  );

  const renderField = (name: string, disabled = false) => {
    const field = fieldsByName.get(name);
    return field ? (
      <RenderField key={name} {...field} disabled={field.disabled || disabled || readOnly} force />
    ) : null;
  };

  const renderPromptField = (name: string) => {
    const field = fieldsByName.get(name);
    return field ? (
      <ConfigPanelAutosizeTextareaField
        key={name}
        name={field.name}
        label={field.label}
        description={field.description}
        disabled={readOnly || field.disabled}
        minHeight={0}
        hideVariablesTrigger
      />
    ) : null;
  };

  const renderModelField = (name: string) => {
    const field = fieldsByName.get(name);
    return field ? (
      <ModelConfigField
        key={name}
        name={field.name}
        showJsonOutput={field.showJsonOutput}
        specialty={field.specialty}
        hideByok={field.hideByok}
        hideGroup
        inline
        disabled={readOnly || field.disabled}
      />
    ) : null;
  };

  if (hasLoadError) {
    return (
      <EmptyState
        Icon={WarningIcon}
        primaryMessage="Voice settings could not be loaded"
        secondaryMessage="Check your connection and try again."
        action={
          readOnly ? undefined : (
            <Button type="button" variant="outline" size="sm" onClick={onRetry}>
              Retry
            </Button>
          )
        }
      />
    );
  }

  if (isLoading || !isFormReady) {
    return (
      <div className="flex h-full items-center justify-center">
        <LoadingSpinner label="Loading agent settings" className="size-5 text-primary" />
      </div>
    );
  }

  return (
    <Tabs
      value={activeSection}
      onValueChange={(value) => setActiveSection(value as VoiceBuilderSectionId)}
      className="flex h-full min-h-0 flex-col"
    >
      <VoiceSectionTabs readiness={readiness} />
      <div className="min-h-0 flex-1 [&>form]:h-full">
        <Form
          methods={form}
          disabled={readOnly}
          checkDirtyForm={!readOnly}
          className="h-full min-h-0 gap-0"
          onSubmit={(event) => {
            event.preventDefault();
            if (!readOnly) void flushNow();
          }}
        >
          <VoicePromptSection renderField={renderField} renderPromptField={renderPromptField} />
          <VoiceEngineSection renderModelField={renderModelField} />
          <VoiceContextSection hasField={(name) => fieldsByName.has(name)} />
          <VoiceBuilderSection
            id="tools"
            intro={
              <div className="space-y-1">
                <VoiceTabHeading label="Tools" title="What the agent can do during a call" />
                <p className="text-hint text-muted-foreground">
                  Each tool connects to an app with a credential, limited to the actions you pick.
                </p>
              </div>
            }
          >
            {fieldsByName.has(VOICE_FIELDS.tools) && (
              <ToolsConfigField
                name={VOICE_FIELDS.tools}
                lockApprovalToAuto
                hideGroup
                disabled={readOnly}
                offerRunPython
              />
            )}
          </VoiceBuilderSection>
          <VoiceHandoverSection />
          <VoicePrivacySection renderField={renderField} renderModelField={renderModelField} />
          <VoiceAnalysisSection renderModelField={renderModelField} />
        </Form>
      </div>
    </Tabs>
  );
};
