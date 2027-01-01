// @vitest-environment jsdom
import { act } from "react";
import { Root, createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CHAT_AGENT_NODE_NAME } from "@/features/react-flow/utils/chat-agent-graph.util";
import { VOICE_AGENT_NODE_NAME } from "@/features/react-flow/utils/voice-agent-graph.util";

import { TEXT_AI_NODE_NAME } from "../../constants/ai-node-names.constant";
import { useDynamicConfigPanelStore } from "../../stores/dcp-store";
import { RenderField } from "../RenderField";

const { toolFieldProps } = vi.hoisted(() => ({
  toolFieldProps: { current: undefined as Record<string, unknown> | undefined },
}));

vi.mock("@avplatform/ui/form", () => ({
  InputField: () => null,
  MultiSelectField: () => null,
  SelectField: () => null,
  SwitchField: () => null,
}));

vi.mock("@/components/Slider/SliderField", () => ({ SliderField: () => null }));
vi.mock("@/components/code-editor/CodeEditorField", () => ({ CodeEditorField: () => null }));
vi.mock("@/components/json-editor/JsonEditorField", () => ({ JsonEditorField: () => null }));

vi.mock("@/features/dynamic-config-panel", () => ({
  ConditionGroupsField: () => null,
  ConfigPanelAutosizeTextareaField: () => null,
  ConfigPanelOuputField: () => null,
}));

vi.mock("../fields-for-form/CardSelectField", () => ({ CardSelectField: () => null }));
vi.mock("../fields-for-form/CloudExecutionSwitchField", () => ({
  CloudExecutionSwitchField: () => null,
}));
vi.mock("../fields-for-form/ConfigPanelModelOutputField", () => ({
  ConfigPanelModelOutputField: () => null,
}));
vi.mock("../fields-for-form/FlowSelectorField", () => ({ FlowSelectorField: () => null }));
vi.mock("../fields-for-form/KnowledgeBaseConfigField", () => ({
  KnowledgeBaseConfigField: () => null,
}));
vi.mock("../fields-for-form/MachineSelectorField", () => ({ MachineSelectorField: () => null }));
vi.mock("../fields-for-form/MemoryConfigField", () => ({ MemoryConfigField: () => null }));
vi.mock("../fields-for-form/ModelConfigField", () => ({ ModelConfigField: () => null }));
vi.mock("../fields-for-form/QueueSelectorField", () => ({ QueueSelectorField: () => null }));
vi.mock("../fields-for-form/SkillsConfigField", () => ({ SkillsConfigField: () => null }));
vi.mock("../fields-for-form/StatusSelectorField", () => ({ StatusSelectorField: () => null }));
vi.mock("../fields-for-form/StringArrayField", () => ({ StringArrayField: () => null }));
vi.mock("../fields-for-form/SuggestionsField", () => ({ SuggestionsField: () => null }));
vi.mock("../fields-for-form/TagInputField", () => ({ TagInputField: () => null }));
vi.mock("../fields-for-form/ToolsConfigField", () => ({
  ToolsConfigField: (props: Record<string, unknown>) => {
    toolFieldProps.current = props;
    return null;
  },
}));
vi.mock("../fields-for-form/VaultCredentialSelectField", () => ({
  VaultCredentialSelectField: () => null,
}));
vi.mock("../fields-for-form/VoiceFeaturesTab", () => ({ VoiceFeaturesTab: () => null }));
vi.mock("../fields-for-form/VoiceRedactionCategoriesField", () => ({
  VoiceRedactionCategoriesField: () => null,
}));
vi.mock("../fields-for-form/VoiceVariablesField", () => ({ VoiceVariablesField: () => null }));
vi.mock("../fields-for-form/prompt-field/PromptConfigFieldV2", () => ({
  PromptConfigFieldV2: () => null,
}));
vi.mock("../fields-for-form/prompt-field/PromptField", () => ({
  PromptConfigField: () => null,
}));
vi.mock("../fields-for-form/rich-text-field/ConfigPanelRichTextField", () => ({
  ConfigPanelRichTextField: () => null,
}));
vi.mock("../queue-condition-groups/QueueConditionGroupsField", () => ({
  QueueConditionGroupsField: () => null,
}));
vi.mock("../queue-condition-groups/QueuePriorityGroupsField", () => ({
  QueuePriorityGroupsField: () => null,
}));

const toolsField = {
  type: "tools-config-select" as const,
  name: "__ToolsConfig__Inferencing",
  direction: "Input" as const,
  defaultValue: [],
  category: "Tools",
};

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  toolFieldProps.current = undefined;
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
});

describe("RenderField Text AI tools", () => {
  it.each([
    [TEXT_AI_NODE_NAME, true],
    [VOICE_AGENT_NODE_NAME, true],
    [CHAT_AGENT_NODE_NAME, false],
  ])("locks tool approval to automatic for %s: %s", (nodeName, locked) => {
    useDynamicConfigPanelStore.setState({
      nodeId: "node-1",
      nodeData: {
        type: "aiNode",
        name: nodeName,
        label: "Tools",
      },
    });

    act(() => {
      root.render(<RenderField {...toolsField} />);
    });

    expect(toolFieldProps.current).toEqual({
      name: "__ToolsConfig__Inferencing",
      lockApprovalToAuto: locked,
      hideGroup: nodeName === TEXT_AI_NODE_NAME,
    });
  });
});
