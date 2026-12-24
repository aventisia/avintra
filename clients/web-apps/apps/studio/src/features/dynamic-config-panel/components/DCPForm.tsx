import { LoadingSpinner } from "@avplatform/ui";
import { Form } from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import {
  BookOpenTextIcon,
  ChatTextIcon,
  CpuIcon,
  FlaskIcon,
  ImageSquareIcon,
  InfoIcon,
  MagnifyingGlassIcon,
  PlayIcon,
  SlidersHorizontalIcon,
  WrenchIcon,
} from "@phosphor-icons/react";
import { type ComponentType, useEffect, useMemo, useState } from "react";
import { useShallow } from "zustand/react/shallow";

import ImproveWithAIButton from "@/features/dynamic-config-panel/components/dcp-tabs/ImproveWithAIButton";
import { VOICE_AGENT_PERSONA_FIELD_NAMES } from "@/features/dynamic-config-panel/utils/voice-agent-prompt-sections.util";
import { CHAT_AGENT_NODE_NAME } from "@/features/react-flow/utils/chat-agent-graph.util";
import { VOICE_AGENT_NODE_NAME } from "@/features/react-flow/utils/voice-agent-graph.util";
import { useIsVersionHistoryRoute } from "@/features/version-history/hooks/useIsVersionHistoryRoute";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { RenderField, shouldRenderField, useDefineDCPForm } from "..";
import { ChatAgentSections } from "./chat-agent/ChatAgentSections";
import { DCPTabsContent } from "./dcp-tabs/DCPTabsContent";
import { DCPTabsFooterWrapper } from "./dcp-tabs/DCPTabsFooterWrapper";
import { DCPTabsList } from "./dcp-tabs/DCPTabsList";
import { DCPTabsListWrapper } from "./dcp-tabs/DCPTabsListWrapper";
import { DCPTabsTrigger } from "./dcp-tabs/DCPTabsTrigger";
import { DCPTabsWrapper } from "./dcp-tabs/DCPTabsWrapper";
import TestTabContent from "./dcp-tabs/node-test-tab/TestTabContent";
import { PersonaPromptAction } from "./fields-for-form/prompt-field/PersonaPromptAction";

const IMAGE_AI_NODE_NAME = "CreateImageAIAgent";

const IMAGE_AI_TAB_ICONS: Record<string, ComponentType<{ className?: string }>> = {
  Models: CpuIcon,
  Inputs: ImageSquareIcon,
};

const CHAT_AGENT_TAB_ICONS: Record<string, ComponentType<{ className?: string }>> = {
  Prompt: ChatTextIcon,
  Engine: CpuIcon,
  Context: BookOpenTextIcon,
  Tools: WrenchIcon,
  Other: SlidersHorizontalIcon,
};

export const DCPForm = ({ readOnly = false }: { readOnly?: boolean }) => {
  const [showOuputFields, setShowOutputFields] = useState(false);

  const isAgentHistory = useIsVersionHistoryRoute();

  // ChatAgent renders its prompt action in the prompt editor header instead of the tab footer.
  const { isChatAgent } = useCurrentFlowStore(
    useShallow((state) => ({
      isChatAgent: state.isChatAgent,
    })),
  );

  // Define form
  const {
    form,
    watch,
    flushNow,
    nodeConfig,
    isFormReady,
    nodeUniqueName,
    inputKeys,
    outputKeys,
    isLoading,
    selectedTab,
    setSelectedTab,
    tabKeys,
  } = useDefineDCPForm({ readOnly });

  const isImageAgentNode = nodeUniqueName === IMAGE_AI_NODE_NAME;

  // Watch all form values
  const watchedValues = watch();

  // Commit the current tab's edits before switching to another tab so the Test
  // tab always sees the latest values. Always persists, even incomplete/invalid.
  const handleTabChange = (tab: string) => {
    if (!readOnly) void flushNow();
    setSelectedTab(tab);
  };

  // Check if output fields should be shown based on node configuration and watched values
  useEffect(() => {
    const renderedOutputFields = nodeConfig?.fields?.filter((field) =>
      shouldRenderField("Output", field, watchedValues),
    );

    setShowOutputFields(Number(renderedOutputFields?.map((field) => field.name)?.length) > 0);
  }, [nodeConfig?.fields, isFormReady, nodeConfig, watchedValues]);

  // The renderable prompt field on the currently selected tab. Used to offer
  // the Improve with AI action without hard-coding the tab name.
  const promptField = useMemo(
    () =>
      nodeConfig?.fields?.find(
        (field) =>
          (field.type === "prompt-input" || field.type === "prompt-input-v2") &&
          (field.category ?? "Inputs") === selectedTab &&
          shouldRenderField("Input", field, watchedValues),
      ),
    [nodeConfig?.fields, selectedTab, watchedValues],
  );

  // Test tab: the standard screen is a dev-only preview, the LLM screen is available everywhere
  // except the prod build's current-version view.
  const testScreenType = nodeConfig?.testScreenType;
  const isTestTabVisible =
    !readOnly &&
    (isAgentHistory
      ? testScreenType == "llmGenerateRequest"
      : import.meta.env.MODE !== "production"
        ? testScreenType == "standard" || testScreenType == "llmGenerateRequest"
        : testScreenType == "llmGenerateRequest");
  const TestIcon = testScreenType == "standard" ? PlayIcon : FlaskIcon;

  // The VoiceAgent persona tab hosts the Generate/Improve action for the
  // Goal/Role/Instructions fields.
  const voicePersonaTab = useMemo(() => {
    if (nodeUniqueName !== VOICE_AGENT_NODE_NAME) return null;

    const personaField = nodeConfig?.fields?.find((field) =>
      VOICE_AGENT_PERSONA_FIELD_NAMES.includes(field.name),
    );

    return personaField ? (personaField.category ?? "Inputs") : null;
  }, [nodeUniqueName, nodeConfig?.fields]);

  const isVoicePersonaTab = voicePersonaTab !== null && selectedTab === voicePersonaTab;

  const isChatAgentSetup = isChatAgent && nodeUniqueName === CHAT_AGENT_NODE_NAME;

  // Return the form
  return (
    <>
      {isLoading ? (
        <div className="flex h-full items-center justify-center gap-2 text-sm">
          <LoadingSpinner className="h-5 w-5 text-primary" />
        </div>
      ) : !isFormReady ? (
        <div className="flex h-full items-center justify-center gap-2 text-sm">
          <MagnifyingGlassIcon className="text-icon h-5 w-5" />
          Configuration not found for this node.
        </div>
      ) : (
        <DCPTabsWrapper setTabValue={handleTabChange} tabValue={selectedTab}>
          <DCPTabsListWrapper className={isChatAgentSetup ? "h-auto pt-4" : "h-[54px] pt-1.5"}>
            <DCPTabsList
              ariaLabel={isChatAgentSetup ? "Chat agent settings" : undefined}
              className={cn(
                isChatAgentSetup && "max-w-full overflow-x-auto [scrollbar-width:none]",
              )}
            >
              {tabKeys?.map((key) => {
                const TabIcon = isImageAgentNode
                  ? IMAGE_AI_TAB_ICONS[key]
                  : isChatAgentSetup
                    ? CHAT_AGENT_TAB_ICONS[key]
                    : undefined;
                return (
                  <DCPTabsTrigger
                    key={key}
                    tabValue={key}
                    className={cn(isChatAgentSetup && "shrink-0")}
                  >
                    {TabIcon && <TabIcon className="size-3.5" />}
                    {key.replace(/([a-z])([A-Z])/g, "$1 $2")}
                  </DCPTabsTrigger>
                );
              })}
              {isTestTabVisible && (
                <DCPTabsTrigger tabValue="Test" handleClick={() => void flushNow()}>
                  <TestIcon className="size-3.5" />
                  Test
                </DCPTabsTrigger>
              )}
            </DCPTabsList>
          </DCPTabsListWrapper>

          <Form
            methods={form}
            disabled={readOnly}
            checkDirtyForm={!readOnly}
            className="min-h-0 flex-1"
            formClassName={selectedTab === "Test" ? "hidden" : "flex min-h-0 flex-1 flex-col"}
            onSubmit={(e) => {
              e.preventDefault();
              if (!readOnly) void flushNow();
            }}
          >
            {isChatAgentSetup ? (
              <ChatAgentSections
                hasField={(name) => !!nodeConfig?.fields?.some((field) => field.name === name)}
              />
            ) : (
              tabKeys?.map((tab, tabNo) => (
                <DCPTabsContent key={tab} tabValue={tab}>
                  {/* Input fields */}
                  <div className="space-y-3.5">
                    {nodeConfig?.fields
                      ?.filter((field) => (field.category ?? "Inputs") == tab)
                      ?.map((field) => {
                        // Check if the field should be rendered based on direction and renderIf conditions
                        if (!shouldRenderField("Input", field, watchedValues)) {
                          //Remove the key from inputKeys if the field is not rendered
                          if (inputKeys.includes(field.name))
                            inputKeys.splice(inputKeys.indexOf(field.name), 1);
                          return null;
                        }

                        // Add the field name to inputKeys if not already present
                        if (!inputKeys.includes(field.name)) inputKeys.push(field.name);

                        // Render the field
                        return <RenderField key={field.name} {...field} />;
                      })}
                  </div>

                  {/* Output fields */}
                  {tabNo == 0 &&
                  showOuputFields &&
                  Number(
                    nodeConfig?.fields?.filter((field) => field.direction == "Output")?.length,
                  ) > 0 ? (
                    <>
                      <h3
                        className={cn(
                          "relative !my-8 flex h-[0.06rem] items-center gap-1 border-[0.5px] border-x-0 border-t-0",
                          nodeConfig?.fields?.filter(
                            (field) =>
                              (field.category ?? "Inputs") == tab && field.direction == "Input",
                          ).length == 0 && "!mt-2",
                        )}
                      >
                        <div className="absolute -top-3">
                          <span className="rounded-full bg-fill px-1.5 py-1 text-xs font-medium text-ink-2">
                            Outputs
                          </span>
                        </div>
                      </h3>

                      <div className="mb-1 mt-3 space-y-3 rounded-lg border bg-sunken px-3.5 py-3">
                        {nodeConfig?.fields?.map((field) => {
                          // Check if the field should be rendered based on direction and renderIf conditions
                          if (!shouldRenderField("Output", field, watchedValues)) {
                            //Remove the key from outputKeys if the field is not rendered
                            if (outputKeys.includes(field.name))
                              outputKeys.splice(outputKeys.indexOf(field.name), 1);
                            return null;
                          }

                          // Add the field name to outputKeys if not already present
                          if (!outputKeys.includes(field.name)) outputKeys.push(field.name);

                          return <RenderField key={field.name} {...field} />;
                        })}
                      </div>
                    </>
                  ) : null}
                </DCPTabsContent>
              ))
            )}

            {/* Prompt helpers / history notice. Changes auto-commit at panel boundaries. */}
            {selectedTab !== "Test" &&
              (isAgentHistory ||
                isVoicePersonaTab ||
                (promptField && !isChatAgent && !isImageAgentNode)) && (
                <DCPTabsFooterWrapper className={cn("justify-between")}>
                  {isVoicePersonaTab && !isAgentHistory && <PersonaPromptAction />}

                  {promptField && !isAgentHistory && !isChatAgent && !isImageAgentNode && (
                    <ImproveWithAIButton
                      disabled={isAgentHistory}
                      name={promptField.name}
                      form={form}
                    />
                  )}

                  {isAgentHistory ? (
                    <div className="flex items-center gap-1 text-muted-foreground">
                      <InfoIcon className="h-3.5 w-3.5" />
                      <span className="mt-0.5 text-xs">Changes will not be saved</span>
                    </div>
                  ) : null}
                </DCPTabsFooterWrapper>
              )}
          </Form>
          {!readOnly && (
            <TestTabContent
              type={nodeConfig?.testScreenType ?? "standard"}
              formData={form.getValues()}
              nodeUniqueName={nodeUniqueName}
            />
          )}
        </DCPTabsWrapper>
      )}
    </>
  );
};
