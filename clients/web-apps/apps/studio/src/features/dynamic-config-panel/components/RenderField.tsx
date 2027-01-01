import { InputField, MultiSelectField, SelectField, SwitchField } from "@avplatform/ui/form";
import { useFormContext } from "react-hook-form";

import { SliderField } from "@/components/Slider/SliderField";
import { CodeEditorField } from "@/components/code-editor/CodeEditorField";
import { JsonEditorField } from "@/components/json-editor/JsonEditorField";
import { VOICE_AGENT_NODE_NAME } from "@/features/react-flow/utils/voice-agent-graph.util";

import {
  ConditionGroupsField,
  ConfigPanelAutosizeTextareaField,
  ConfigPanelOuputField,
  DCPFieldSchemaType,
} from "..";
import { hasAiNodeTabs } from "../constants/ai-node-tabs.constant";
import { CHAT_AGENT_FIELDS } from "../constants/chat-agent-fields.constant";
import { useDynamicConfigPanelStore } from "../stores/dcp-store";
import { shouldLockToolApprovalToAuto } from "../utils/tool-approval-lock.util";
import { CardSelectField } from "./fields-for-form/CardSelectField";
import { CloudExecutionSwitchField } from "./fields-for-form/CloudExecutionSwitchField";
import { CodeDialogField } from "./fields-for-form/CodeDialogField.ee";
import { ConfigPanelModelOutputField } from "./fields-for-form/ConfigPanelModelOutputField";
import { FlowSelectorField } from "./fields-for-form/FlowSelectorField";
import { KnowledgeBaseConfigField } from "./fields-for-form/KnowledgeBaseConfigField";
import { MachineSelectorField } from "./fields-for-form/MachineSelectorField";
import { MemoryConfigField } from "./fields-for-form/MemoryConfigField";
import { ModelConfigField } from "./fields-for-form/ModelConfigField";
import { NameValueListField } from "./fields-for-form/NameValueListField.ee";
import { QueueSelectorField } from "./fields-for-form/QueueSelectorField";
import { SkillsConfigField } from "./fields-for-form/SkillsConfigField";
import { StatusSelectorField } from "./fields-for-form/StatusSelectorField";
import { StringArrayField } from "./fields-for-form/StringArrayField";
import { SuggestionsField } from "./fields-for-form/SuggestionsField";
import { TagInputField } from "./fields-for-form/TagInputField";
import { ToolsConfigField } from "./fields-for-form/ToolsConfigField";
import { VaultCredentialSelectField } from "./fields-for-form/VaultCredentialSelectField";
import { VoiceFeaturesTab } from "./fields-for-form/VoiceFeaturesTab";
import { VoiceRedactionCategoriesField } from "./fields-for-form/VoiceRedactionCategoriesField";
import { VoiceVariablesField } from "./fields-for-form/VoiceVariablesField";
import { PromptConfigFieldV2 } from "./fields-for-form/prompt-field/PromptConfigFieldV2";
import { PromptConfigField } from "./fields-for-form/prompt-field/PromptField";
import { ConfigPanelRichTextField } from "./fields-for-form/rich-text-field/ConfigPanelRichTextField";
import { QueueConditionGroupsField } from "./queue-condition-groups/QueueConditionGroupsField";
import { QueuePriorityGroupsField } from "./queue-condition-groups/QueuePriorityGroupsField";

const isVoiceFeaturesField = (field: DCPFieldSchemaType): boolean =>
  field.category === "Features" &&
  /^__\w+__Voice$/.test(field.name) &&
  useDynamicConfigPanelStore.getState().nodeData?.name === VOICE_AGENT_NODE_NAME;

// Helper to render the correct field type
export const RenderField = ({ force, ...field }: DCPFieldSchemaType & { force?: boolean }) => {
  const formState = useFormContext()?.formState;
  const disabled = Boolean(field.disabled || formState?.disabled);
  const fieldWithDisabled = { ...field, disabled };

  // IMPORTANT NOTE: sibling Features fields return null here; the untouched DCPForm loop and
  // useDefineDCPForm derivation still own the 18-key inputKeys retention.
  if (!force && isVoiceFeaturesField(field)) {
    return field.name === "__VariablesEnabled__Voice" ? <VoiceFeaturesTab /> : null;
  }

  // Create base props for the field
  const baseProps = {
    name: field.name,
    label: field.label,
    description: field.description,
    disabled,
  };

  // Render the field based on its type
  switch (field.type) {
    case "number":
    case "email":
    case "file":
    case "color":
    case "time":
    case "password":
      return <InputField {...baseProps} type={field.type} fieldSize="sm" />;
    case "text":
    case "textarea":
      return <ConfigPanelAutosizeTextareaField {...baseProps} minHeight={0} />;
    case "rich-text":
      return <ConfigPanelRichTextField {...baseProps} richTextIf={field.richTextIf} />;
    case "select":
      return (
        <SelectField
          {...baseProps}
          matchPopoverWidth={true}
          selectOptions={field.selectOptions || []}
          size="sm"
        />
      );
    case "switch":
      return (
        <SwitchField
          {...baseProps}
          label={field.label || ""}
          description={field.description || ""}
          size="sm"
        />
      );
    case "condition-groups":
      return <ConditionGroupsField {...fieldWithDisabled} />;
    case "config-panel-output":
      return <ConfigPanelOuputField {...baseProps} />;
    case "credentials-select":
      return <VaultCredentialSelectField {...baseProps} />;
    case "config-panel-model-output":
      return <ConfigPanelModelOutputField {...baseProps} />;
    case "model-config-select":
      return (
        <ModelConfigField
          name={field.name}
          showJsonOutput={field.showJsonOutput}
          specialty={field.specialty}
          hideByok={field.hideByok}
          hideGroup={hasAiNodeTabs(useDynamicConfigPanelStore.getState().nodeData?.name)}
          disabled={disabled}
        />
      );
    case "tools-config-select": {
      const nodeName = useDynamicConfigPanelStore.getState().nodeData?.name;
      return (
        <ToolsConfigField
          name={field.name}
          lockApprovalToAuto={shouldLockToolApprovalToAuto(nodeName)}
          hideGroup={hasAiNodeTabs(nodeName)}
          {...(disabled ? { disabled: true } : {})}
        />
      );
    }
    case "voice-config-select":
      // IMPORTANT NOTE: this schema entry stays load-bearing for form defaults and Zod
      // generation; its UI renders inline inside ModelConfigField for TTS-capable nodes.
      return null;
    case "prompt-input":
      return <PromptConfigField {...baseProps} rows={field.min ?? 5} />;
    case "prompt-input-v2":
      return <PromptConfigFieldV2 {...baseProps} showTokenCount={field.showTokenCount} />;
    case "multi-selector":
      return <MultiSelectField {...baseProps} selectOptions={field.selectOptions || []} />;
    case "slider":
      return (
        <SliderField
          {...baseProps}
          min={field.min}
          max={field.max}
          step={0.1}
          className="resize-none text-sm"
        />
      );
    case "knowledge-base-config":
      return <KnowledgeBaseConfigField name={field.name} disabled={disabled} />;
    case "skills-config":
      return <SkillsConfigField name={field.name} disabled={disabled} />;

    case "memory-config":
      return <MemoryConfigField name={field.name} disabled={disabled} />;
    case "json-editor":
      return field.name === CHAT_AGENT_FIELDS.variables ? (
        <VoiceVariablesField {...baseProps} />
      ) : (
        <JsonEditorField {...baseProps} className={field.className} />
      );
    case "voice-redaction-categories":
      return <VoiceRedactionCategoriesField {...baseProps} />;
    case "queue-select":
      return <QueueSelectorField {...baseProps} selectOptions={[]} size="sm" />;
    case "flow-select":
      return <FlowSelectorField {...baseProps} />;
    case "cloud-execution-switch":
      return <CloudExecutionSwitchField {...baseProps} dependsOn={field.dependsOn} />;
    case "machine-select":
      return <MachineSelectorField {...baseProps} dependsOn={field.dependsOn} />;
    case "queue-status-select":
      return <StatusSelectorField {...baseProps} size="sm" />;
    case "queue-conditional-group":
      return <QueueConditionGroupsField {...fieldWithDisabled} />;
    case "queue-priority-group":
      return <QueuePriorityGroupsField {...fieldWithDisabled} />;
    case "string-array":
      return <StringArrayField {...fieldWithDisabled} size="sm" />;
    case "tag-input":
      return <TagInputField {...fieldWithDisabled} size="sm" />;
    case "card-select":
      return (
        <CardSelectField
          {...fieldWithDisabled}
          selectOptions={field.selectOptions ?? []}
          size="sm"
        />
      );
    case "suggestions":
      return <SuggestionsField {...fieldWithDisabled} size="sm" />;
    case "code-editor":
      return <CodeEditorField {...fieldWithDisabled} className={field.className} />;
    case "code-dialog":
      return <CodeDialogField {...fieldWithDisabled} />;
    case "name-value-list":
      return <NameValueListField {...fieldWithDisabled} />;
    default:
      return null;
  }
};
