import { Badge } from "@avplatform/ui/badge";
import { useEffect, useMemo, useState } from "react";
import { useFormContext } from "react-hook-form";

import { VOICE_AGENT_NODE_NAME } from "@/features/react-flow/utils/voice-agent-graph.util";
import {
  hasRedactionModel,
  redactionCategoryCount,
} from "@/utils/voice-redaction/voice-redaction.util";

import { getCachedNodeConfig, getNodeConfig } from "../../apis/get-node-config";
import { useDynamicConfigPanelStore } from "../../stores/dcp-store";
import { DCPFieldSchemaType } from "../../types/dcp-field-schema-type";
import { RenderField } from "../RenderField";
import { GroupedFieldsWrapper } from "./GroupedFieldsWrapper";
import { VoiceFeatureCard, VoiceFeatureStatusBadge } from "./VoiceFeatureCard";
import { VoicePronunciationField, toPronunciationRows } from "./VoicePronunciationField";
import { VoiceVariablesField } from "./VoiceVariablesField";
import { VoiceWebhookField } from "./VoiceWebhookField";
import {
  PRONUNCIATION_FIELD_NAME,
  PRONUNCIATION_TOGGLE_NAME,
  usePronunciationProviderNote,
} from "./voice-pronunciation.hook";

const VOICE_FEATURES_CATEGORY = "Features";

const TOGGLE_NAMES = {
  variables: "__VariablesEnabled__Voice",
  escalation: "__EscalationEnabled__Voice",
  transcriptWebhook: "__TranscriptWebhookEnabled__Voice",
  sfx: "__SfxEnabled__Voice",
  sfxToolCallCue: "__SfxToolCallCueEnabled__Voice",
  sfxAmbience: "__SfxAmbienceEnabled__Voice",
} as const;

const CONFIG_FIELD_NAMES = {
  variables: ["__Variables__Voice"],
  escalation: [
    "__EscalationDestination__Voice",
    "__EscalationCondition__Voice",
    "__EscalationFallback__Voice",
  ],
  transcriptWebhook: ["__TranscriptWebhookUrl__Voice", "__TranscriptWebhookSecret__Voice"],
  redaction: [
    "__RedactionTranscriptEnabled__Voice",
    "__RedactionRecordingEnabled__Voice",
    "__RedactionCategories__Voice",
    "__ModelConfig__Redaction",
  ],
  sfx: ["__SfxToolCallCueUrl__Voice", "__SfxAmbienceUrl__Voice"],
  comingSoon: ["__VirtualAvatar__Voice", "__ScreenShare__Voice", "__CameraFeed__Voice"],
} as const;

type CachedNodeConfig = DCPFieldSchemaType[] | { fields?: DCPFieldSchemaType[] };

const isNonBlankString = (value: unknown): boolean =>
  typeof value === "string" && value.trim().length > 0;

const isHttpsUrl = (value: unknown): boolean => {
  if (typeof value !== "string" || value.trim().length === 0) return false;

  try {
    return new URL(value.trim()).protocol === "https:";
  } catch {
    return false;
  }
};

const hasObjectEntries = (value: unknown): boolean =>
  typeof value === "object" &&
  value !== null &&
  !Array.isArray(value) &&
  Object.keys(value).length > 0;

const normalizeFields = (config: CachedNodeConfig | undefined): DCPFieldSchemaType[] =>
  Array.isArray(config) ? config : (config?.fields ?? []);

/** Renders the Voice Agent Features tab as persisted feature cards. */
export const VoiceFeaturesTab = () => {
  const nodeName = useDynamicConfigPanelStore((state) => state.nodeData?.name);
  const [fallbackFields, setFallbackFields] = useState<DCPFieldSchemaType[] | null>(null);

  const cachedFields = useMemo(
    () => normalizeFields(getCachedNodeConfig(nodeName ?? "") as CachedNodeConfig | undefined),
    [nodeName],
  );

  useEffect(() => {
    if (!nodeName || cachedFields.length > 0) return;

    let active = true;
    getNodeConfig(nodeName)
      .then((config) => {
        if (active) setFallbackFields(normalizeFields(config as unknown as CachedNodeConfig));
      })
      .catch(() => {
        if (active) setFallbackFields([]);
      });

    return () => {
      active = false;
    };
  }, [nodeName, cachedFields.length]);

  const allFields = useMemo(
    () => (cachedFields.length > 0 ? cachedFields : (fallbackFields ?? [])),
    [cachedFields, fallbackFields],
  );
  const featuresFields = useMemo(
    () => allFields.filter((field) => field.category === VOICE_FEATURES_CATEGORY),
    [allFields],
  );
  const fieldByName = useMemo(
    () => new Map(featuresFields.map((field) => [field.name, field])),
    [featuresFields],
  );

  const { watch, formState } = useFormContext();
  const rootDisabled = formState.disabled;
  const pronunciationNote = usePronunciationProviderNote();

  if (!nodeName || nodeName !== VOICE_AGENT_NODE_NAME || featuresFields.length === 0) return null;

  const variablesEnabled = watch(TOGGLE_NAMES.variables) === true;
  const escalationEnabled = watch(TOGGLE_NAMES.escalation) === true;
  const webhookEnabled = watch(TOGGLE_NAMES.transcriptWebhook) === true;

  const sfxEnabled = watch(TOGGLE_NAMES.sfx) === true;
  const pronunciationEnabled = watch(PRONUNCIATION_TOGGLE_NAME) === true;
  const pronunciationTermCount = toPronunciationRows(watch(PRONUNCIATION_FIELD_NAME)).rows.length;

  const variablesValue = watch("__Variables__Voice");
  const escalationDestination = watch("__EscalationDestination__Voice");
  const escalationCondition = watch("__EscalationCondition__Voice");
  const webhookUrl = watch("__TranscriptWebhookUrl__Voice");
  const redactionCategories = watch("__RedactionCategories__Voice");
  const redactionModel = watch("__ModelConfig__Redaction");
  const redactionEnabled =
    watch("__RedactionTranscriptEnabled__Voice") === true ||
    watch("__RedactionRecordingEnabled__Voice") === true;
  const cueUrl = watch("__SfxToolCallCueUrl__Voice");
  const ambienceUrl = watch("__SfxAmbienceUrl__Voice");
  const cueToggle = watch(TOGGLE_NAMES.sfxToolCallCue);
  const ambienceToggle = watch(TOGGLE_NAMES.sfxAmbience);

  const variablesToggle = fieldByName.get(TOGGLE_NAMES.variables);
  const escalationToggle = fieldByName.get(TOGGLE_NAMES.escalation);
  const webhookToggle = fieldByName.get(TOGGLE_NAMES.transcriptWebhook);
  const sfxToggle = fieldByName.get(TOGGLE_NAMES.sfx);
  const pronunciationToggle = fieldByName.get(PRONUNCIATION_TOGGLE_NAME);

  const renderConfigField = (name: string, disabled = false) => {
    const field = fieldByName.get(name);
    if (!field) return null;

    return (
      <RenderField
        key={field.name}
        {...field}
        disabled={field.disabled || disabled || rootDisabled}
        force
      />
    );
  };

  return (
    <div className="space-y-3">
      <VoiceFeatureCard
        title="Dynamic Variables"
        description="Fill {{name}} placeholders during pipeline conversations. Realtime sessions do not resolve them."
        toggleName={TOGGLE_NAMES.variables}
        toggleDescription={variablesToggle?.description}
        fieldNames={[...CONFIG_FIELD_NAMES.variables, TOGGLE_NAMES.variables]}
        badge={
          <VoiceFeatureStatusBadge
            enabled={variablesEnabled}
            configured={hasObjectEntries(variablesValue)}
          />
        }
      >
        <VoiceVariablesField
          name="__Variables__Voice"
          disabled={!variablesEnabled || rootDisabled}
          label={fieldByName.get("__Variables__Voice")?.label}
          description={fieldByName.get("__Variables__Voice")?.description}
          size="sm"
        />
      </VoiceFeatureCard>

      <VoiceFeatureCard
        title="Escalation"
        description="Store who a caller should reach and when."
        toggleName={TOGGLE_NAMES.escalation}
        toggleDescription={escalationToggle?.description}
        fieldNames={[...CONFIG_FIELD_NAMES.escalation, TOGGLE_NAMES.escalation]}
        badge={
          <VoiceFeatureStatusBadge
            enabled={escalationEnabled}
            configured={
              isNonBlankString(escalationDestination) || isNonBlankString(escalationCondition)
            }
          />
        }
      >
        {renderConfigField("__EscalationDestination__Voice", !escalationEnabled)}
        {renderConfigField("__EscalationCondition__Voice", !escalationEnabled)}
        {renderConfigField("__EscalationFallback__Voice", !escalationEnabled)}
        <p className="text-2xs text-muted-foreground">
          Phone transfer is not available. Values are stored for a later runtime change.
        </p>
      </VoiceFeatureCard>

      <VoiceFeatureCard
        title="Transcript Webhook"
        description="Send the transcript once a deployed voice conversation is archived."
        toggleName={TOGGLE_NAMES.transcriptWebhook}
        toggleDescription={webhookToggle?.description}
        fieldNames={[...CONFIG_FIELD_NAMES.transcriptWebhook, TOGGLE_NAMES.transcriptWebhook]}
        badge={
          <VoiceFeatureStatusBadge enabled={webhookEnabled} configured={isHttpsUrl(webhookUrl)} />
        }
      >
        <VoiceWebhookField
          disabled={!webhookEnabled || rootDisabled}
          size="sm"
          urlLabel={fieldByName.get("__TranscriptWebhookUrl__Voice")?.label}
          urlDescription={fieldByName.get("__TranscriptWebhookUrl__Voice")?.description}
          secretLabel={fieldByName.get("__TranscriptWebhookSecret__Voice")?.label}
          secretDescription={fieldByName.get("__TranscriptWebhookSecret__Voice")?.description}
        />
        <p className="text-2xs text-muted-foreground">
          Delivery runs once after archive; failures are logged and never interrupt the
          conversation. The secret is stored with the flow for a later runtime change; requests are
          not signed yet.
        </p>
      </VoiceFeatureCard>

      <VoiceFeatureCard
        title="Personal Data Redaction"
        description="Remove personal data from saved transcripts, chat history, webhooks, and stored recordings using the categories you define."
        fieldNames={[...CONFIG_FIELD_NAMES.redaction]}
        badge={
          <Badge variant="outline">
            {redactionCategoryCount(redactionCategories) > 0
              ? `${redactionCategoryCount(redactionCategories)} categories`
              : "No categories"}
          </Badge>
        }
      >
        {renderConfigField("__RedactionTranscriptEnabled__Voice")}
        {renderConfigField("__RedactionRecordingEnabled__Voice")}
        {renderConfigField("__ModelConfig__Redaction")}
        {renderConfigField("__RedactionCategories__Voice")}
        {redactionEnabled && redactionCategoryCount(redactionCategories) === 0 && (
          <p className="text-2xs text-warn">
            Add at least one category. Nothing will be redacted without a category.
          </p>
        )}
        {redactionEnabled &&
          redactionCategoryCount(redactionCategories) > 0 &&
          !hasRedactionModel(redactionModel) && (
            <p className="text-2xs text-warn">
              Pick an AI redaction model. Redaction cannot be published without one.
            </p>
          )}
        <p className="text-2xs text-muted-foreground">
          Transcript redaction removes matching data from saved transcripts, chat history, and
          webhooks; live captions keep the actual values. Voice redaction mutes matching speech in
          the stored recording after the call ends.
        </p>
      </VoiceFeatureCard>

      <VoiceFeatureCard
        title="Sound Effects"
        description="Play browser sounds for tool calls and voice sessions."
        toggleName={TOGGLE_NAMES.sfx}
        toggleDescription={sfxToggle?.description}
        fieldNames={[
          ...CONFIG_FIELD_NAMES.sfx,
          TOGGLE_NAMES.sfx,
          TOGGLE_NAMES.sfxToolCallCue,
          TOGGLE_NAMES.sfxAmbience,
        ]}
        badge={
          <VoiceFeatureStatusBadge
            enabled={sfxEnabled}
            configured={isNonBlankString(cueUrl) || isNonBlankString(ambienceUrl)}
          />
        }
      >
        <GroupedFieldsWrapper groupName="Tool-call cue">
          {renderConfigField(TOGGLE_NAMES.sfxToolCallCue)}
          {renderConfigField("__SfxToolCallCueUrl__Voice", cueToggle === false)}
        </GroupedFieldsWrapper>
        <GroupedFieldsWrapper groupName="Ambience">
          {renderConfigField(TOGGLE_NAMES.sfxAmbience)}
          {renderConfigField("__SfxAmbienceUrl__Voice", ambienceToggle === false)}
        </GroupedFieldsWrapper>
        <p className="text-2xs text-muted-foreground">
          Thinking sound, volume, and chance controls are not available yet. Sounds play in the
          browser only.
        </p>
      </VoiceFeatureCard>

      <VoiceFeatureCard
        title="Pronunciation"
        description="Names, acronyms and jargon, spoken the way you want them."
        toggleName={PRONUNCIATION_TOGGLE_NAME}
        toggleDescription={pronunciationToggle?.description}
        fieldNames={[PRONUNCIATION_FIELD_NAME, PRONUNCIATION_TOGGLE_NAME]}
        badge={
          <VoiceFeatureStatusBadge
            enabled={pronunciationEnabled}
            configured={pronunciationTermCount > 0}
          />
        }
      >
        <VoicePronunciationField
          name={PRONUNCIATION_FIELD_NAME}
          disabled={!pronunciationEnabled || rootDisabled}
          size="sm"
        />
        {pronunciationNote && <p className="text-2xs text-muted-foreground">{pronunciationNote}</p>}
      </VoiceFeatureCard>

      <VoiceFeatureCard
        title="Coming soon"
        description="These capabilities are not available yet."
        badge={<Badge variant="outline">Coming soon</Badge>}
        fieldNames={[...CONFIG_FIELD_NAMES.comingSoon]}
      >
        {CONFIG_FIELD_NAMES.comingSoon.map((name) => renderConfigField(name))}
      </VoiceFeatureCard>
    </div>
  );
};
