import { type ChatModelSelection } from "@avplatform/assistant-chat";
import {
  ChatBuildContext,
  type ChatEffort,
  ChatEffortPicker,
  ChatKeepVariablesToggle,
  ChatPdfPagesContext,
  ChatSession,
  ChatWebSearchToggle,
  toSuggestedActionStarters,
} from "@avplatform/chat";
import { Skeleton } from "@avplatform/ui";
import { ModelProviderEnum } from "@avplatform/ui/enums";
import { useBranding, useSandboxAvailability } from "@avplatform/ui/hooks";
import { cn } from "@avplatform/ui/lib";
import { ModelPicker } from "@avplatform/ui/model-picker";
import { useBaseLayoutStore, useUserSessionStore } from "@avplatform/ui/stores";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import { BrandIcon } from "@/components/brand-icon/BrandIcon";
import { ROLE_TA } from "@/constants/roles";
import { ConnectorConnectDialog } from "@/features/02-configure/tools/components/connectors/ConnectorConnectDialog";
import { workspaceChatSessionHost } from "@/features/04-assist/workspace-chat/utils/workspace-chat-session-host.util";
import {
  findModelProviderDefinition,
  getProviderIconByType,
} from "@/features/05-tenant-admin/model-providers";

import { getConversation, updateLandingConversationSettings } from "../apis/conversation.apis";
import { transcribeSpeech } from "../apis/speech.apis";
import {
  HOME_CHAT_AGENT_PARAM,
  HOME_CHAT_CONVERSATION_QUERY_KEY,
  HOME_CHAT_HISTORY_QUERY_KEY,
  HOME_CHAT_NEW_DRAFT_KEY,
} from "../constants/home-chat.constant";
import { type AssistChatAgentDto } from "../dtos/assist-chat-agent.dto";
import { useHomeChatAgent } from "../hooks/useHomeChatAgent.hook";
import { useHomeChatBuild } from "../hooks/useHomeChatBuild.hook";
import { useHomeChatCommands } from "../hooks/useHomeChatCommands.hook";
import { useHomeChatConnectors } from "../hooks/useHomeChatConnectors.hook";
import { useHomeChatDestinations } from "../hooks/useHomeChatDestinations.hook";
import { useHomeChatMentions } from "../hooks/useHomeChatMentions.hook";
import { createHomeChatAgentModel, useHomeChatModels } from "../hooks/useHomeChatModels.hook";
import { useHomeChatStarters } from "../hooks/useHomeChatStarters.hook";
import { useKeepVariables } from "../hooks/useKeepVariables.hook";
import { resolveHomeChatFlowVersionId } from "../utils/home-chat-link.util";
import {
  type HomeChatComposerPreferences,
  getHomeChatComposerPreferences,
  getHomeChatRememberedSettings,
  resolveHomeChatModel,
  saveHomeChatComposerPreferences,
} from "../utils/home-chat-model-preference.util";
import { HomeChatComposerToolsSkeleton } from "./HomeChatComposerToolsSkeleton";
import { HomeChatConfigureModelsLink } from "./HomeChatConfigureModelsLink";
import { HomeChatNoModelNotice } from "./HomeChatNoModelNotice";
import { HomeChatPdfPages } from "./HomeChatPdfPages";
import { HomeChatWelcome } from "./HomeChatWelcome";

const PREVIEW_PARAM = "file";

type HomeChatThreadProps = {
  /** Thread instance key from the session hook; changes on chat navigation. */
  sessionKey?: number;
  conversationId?: string;
  /** The published agent this thread runs on, when the URL names one. */
  flowVersionId?: string;
  /** Agent already fetched for the same id; when given, the thread skips its own fetch. */
  agent?: AssistChatAgentDto | null;
  /** Whether that hoisted agent fetch is still running; its presence enables the hoist. */
  isAgentLoading?: boolean;
  isTemporary?: boolean;
  onConversationCreated: (conversationId: string, flowVersionId?: string | null) => void;
  onConversationMissing: () => void;
};

/** One Home conversation, from its first message or its saved history. */
const HomeChatThreadBody = (props: HomeChatThreadProps) => {
  const {
    models,
    groups,
    speechModel,
    dictationEnabled,
    hasUsableModel,
    isSuccess: areModelsLoaded,
    isError: haveModelsFailed,
  } = useHomeChatModels();
  const tenantId = useUserSessionStore((state) => state.userSession?.tenantId ?? "");
  const userEmail = useUserSessionStore((state) => state.userSession?.email ?? "");
  const isAdminRoleSelected = useBaseLayoutStore((state) => state.selectedRoles.includes(ROLE_TA));
  const [preferences] = useState(() => getHomeChatComposerPreferences(tenantId, userEmail));
  const [pickedModelKey, setPickedModelKey] = useState<string | null>(preferences.modelKey);
  const [effort, setEffort] = useState<ChatEffort | null>(preferences.effort);
  const [webSearch, setWebSearch] = useState(preferences.webSearch);
  const pickedBeforeLoadRef = useRef({ model: false, effort: false, webSearch: false });
  const { keepVariables, setKeepVariables, keepForCreatedChat } = useKeepVariables(
    props.conversationId,
  );

  const initialConversationIdRef = useRef(props.conversationId);
  const isRestorable =
    !!props.conversationId &&
    !props.isTemporary &&
    initialConversationIdRef.current === props.conversationId;
  const conversationQuery = useQuery({
    queryKey: [...HOME_CHAT_CONVERSATION_QUERY_KEY, props.conversationId],
    queryFn: () => getConversation(props.conversationId!),
    enabled: isRestorable,
    retry: false,
    staleTime: 0,
    refetchOnMount: "always",
  });
  const [hasAppliedSettings, setHasAppliedSettings] = useState(false);
  const conversationFlowVersionId = conversationQuery.data?.data.flowVersionId;
  // IMPORTANT NOTE: the stored conversation owns its agent — once its load resolves, its flowVersionId wins over ?agent=, so a stale or forged param can never rebind an opened chat.
  const effectiveFlowVersionId = resolveHomeChatFlowVersionId(
    conversationFlowVersionId,
    !!conversationQuery.data,
    props.flowVersionId,
  );
  const isConversationUnresolved = isRestorable && !conversationQuery.data;
  const runtimeFlowVersionId = isConversationUnresolved ? undefined : effectiveFlowVersionId;
  const isAgentChat = !!runtimeFlowVersionId;
  const isAgentRoute = !!props.flowVersionId;
  const isAgentHoisted = props.isAgentLoading !== undefined;
  const hookAgent = useHomeChatAgent(isAgentHoisted ? undefined : runtimeFlowVersionId);
  const agent = isAgentHoisted ? (props.agent ?? undefined) : hookAgent.agent;
  const isAgentLoading = isAgentHoisted ? (props.isAgentLoading ?? false) : hookAgent.isLoading;
  const isAgentPending = isAgentRoute && (isConversationUnresolved || isAgentLoading);
  const agentModel = useMemo(
    () =>
      agent?.modelProvider && agent.modelId
        ? createHomeChatAgentModel(
            agent.modelProvider,
            agent.modelId,
            getProviderIconByType(
              findModelProviderDefinition(agent.modelProvider)?.value as ModelProviderEnum,
            ),
          )
        : null,
    [agent?.modelProvider, agent?.modelId],
  );
  const agentGroups = useMemo(
    () =>
      agentModel
        ? [
            {
              provider: agentModel.provider,
              label: agentModel.providerLabel,
              icon: agentModel.providerIcon,
              models: [agentModel],
            },
          ]
        : [],
    [agentModel],
  );
  const selectedModel = isAgentChat
    ? agentModel
    : resolveHomeChatModel(models, pickedModelKey, preferences.modelKey);
  useEffect(() => {
    if (
      isAgentChat ||
      !isRestorable ||
      hasAppliedSettings ||
      !areModelsLoaded ||
      !conversationQuery.isFetchedAfterMount ||
      conversationQuery.isError ||
      !conversationQuery.data
    )
      return;
    setHasAppliedSettings(true);
    const remembered = getHomeChatRememberedSettings(conversationQuery.data.data);
    if (!remembered) return;
    const isModelOffered = models.some((model) => model.key === remembered.modelKey);
    const picked = pickedBeforeLoadRef.current;
    if (!picked.model) setPickedModelKey(remembered.modelKey);
    if (!picked.effort) setEffort(isModelOffered ? remembered.effort : null);
    if (!picked.webSearch) setWebSearch(remembered.webSearch);
  }, [
    isAgentChat,
    isRestorable,
    hasAppliedSettings,
    areModelsLoaded,
    models,
    conversationQuery.data,
    conversationQuery.isFetchedAfterMount,
    conversationQuery.isError,
  ]);
  const isRestoringSettings =
    isConversationUnresolved ||
    (isAgentChat
      ? isAgentLoading
      : isRestorable && !hasAppliedSettings && !conversationQuery.isError && !haveModelsFailed);
  const isAgentUnavailable = isAgentChat && !isAgentLoading && !agentModel;
  const sendBlockedNotice = isConversationUnresolved
    ? "Still opening this chat — send again in a moment."
    : isAgentUnavailable
      ? "This agent is unavailable, so this chat can't send right now."
      : undefined;

  const { isAvailable: isSandboxAvailable, isLoading: isSandboxLoading } = useSandboxAvailability();
  const buildHost = useHomeChatBuild({
    isBuildChat: !isAgentChat && !isAgentRoute && !props.isTemporary && !isConversationUnresolved,
    isSandboxAvailable,
    isSandboxKnown: !isSandboxLoading,
    model: selectedModel,
  });
  const canKeepVariables =
    isSandboxAvailable && !props.isTemporary && (!isAgentChat || !!agent?.runsPython);
  const handleConversationCreated = (conversationId: string, flowVersionId?: string | null) => {
    keepForCreatedChat(conversationId);
    props.onConversationCreated(conversationId, flowVersionId);
  };

  const keepVariablesToggle = canKeepVariables && (
    <ChatKeepVariablesToggle value={keepVariables} onChange={setKeepVariables} />
  );

  const modelSelectionRef = useRef<ChatModelSelection | null>(null);
  modelSelectionRef.current =
    isAgentChat || !selectedModel
      ? null
      : {
          provider: selectedModel.provider,
          model: selectedModel.modelId,
          reasoningEffort: (selectedModel.supportsEffort && effort) || undefined,
          webSearch: (selectedModel.supportsWebSearch && webSearch) || undefined,
        };
  const rememberPreferences = (next: HomeChatComposerPreferences) =>
    saveHomeChatComposerPreferences(tenantId, userEmail, next);
  const persistSettings = (
    model: { provider: string; modelId: string } | null | undefined,
    nextEffort: ChatEffort | null,
    nextWebSearch: boolean,
  ) => {
    if (!props.conversationId || props.isTemporary) return;
    void updateLandingConversationSettings({
      id: props.conversationId,
      modelProvider: model?.provider ?? null,
      modelId: model?.modelId ?? null,
      reasoningEffort: nextEffort,
      webSearch: nextWebSearch,
    }).catch(() => toast.error("Couldn't save the chat settings"));
  };
  const selectModel = (key: string | null) => {
    if (!key) return;
    pickedBeforeLoadRef.current.model = true;
    setPickedModelKey(key);
    rememberPreferences({ modelKey: key, effort, webSearch });
    persistSettings(resolveHomeChatModel(models, key), effort, webSearch);
  };
  const selectEffort = (next: ChatEffort | null) => {
    pickedBeforeLoadRef.current.effort = true;
    setEffort(next);
    rememberPreferences({ modelKey: selectedModel?.key ?? null, effort: next, webSearch });
    persistSettings(selectedModel, next, webSearch);
  };
  const toggleWebSearch = (next: boolean) => {
    pickedBeforeLoadRef.current.webSearch = true;
    setWebSearch(next);
    rememberPreferences({ modelKey: selectedModel?.key ?? null, effort, webSearch: next });
    persistSettings(selectedModel, effort, next);
  };

  const destinations = useHomeChatDestinations();
  const destinationsRef = useRef(destinations);
  destinationsRef.current = destinations;
  const genericStarters = useHomeChatStarters(destinations);
  const agentStarters = useMemo(
    () => (isAgentChat ? toSuggestedActionStarters(agent?.defaultActions) : []),
    [isAgentChat, agent],
  );
  const starters = isAgentRoute ? agentStarters : genericStarters;
  const fileMentions = useHomeChatMentions();
  const {
    connectors,
    mentions: connectorMentions,
    getConnectorTurn,
    reconnect,
    isLoading: areConnectorsLoading,
    catalog: connectorCatalog,
  } = useHomeChatConnectors(props.sessionKey);
  const mentions = isAgentChat ? fileMentions : [...connectorMentions, ...fileMentions];
  const mentionsRef = useRef(mentions);
  mentionsRef.current = mentions;
  const navigate = useNavigate();
  const commands = useHomeChatCommands(
    isAgentChat ? { agentSkills: agent?.skills, isAgentChat: true } : undefined,
  );

  const [searchParams, setSearchParams] = useSearchParams();
  const previewId = searchParams.get(PREVIEW_PARAM);
  const urlAgentParam = searchParams.get(HOME_CHAT_AGENT_PARAM) ?? undefined;
  useEffect(() => {
    if (!conversationQuery.data) return;
    const stored = conversationQuery.data.data.flowVersionId ?? undefined;
    if (stored === urlAgentParam) return;
    setSearchParams(
      (params) => {
        if (stored) params.set(HOME_CHAT_AGENT_PARAM, stored);
        else params.delete(HOME_CHAT_AGENT_PARAM);
        return params;
      },
      { replace: true },
    );
  }, [conversationQuery.data, urlAgentParam, setSearchParams]);
  const setPreviewId = (id: string | null) =>
    setSearchParams(
      (params) => {
        if (id) params.set(PREVIEW_PARAM, id);
        else params.delete(PREVIEW_PARAM);
        return params;
      },
      { replace: true },
    );
  const queryClient = useQueryClient();
  // The server titles and reorders the chat as the turn starts, so the history refreshes on the first reply frame and again once the turn ends.
  const isHistoryFreshRef = useRef(false);
  const refreshHistory = (onlyOncePerTurn: boolean) => {
    if (onlyOncePerTurn && isHistoryFreshRef.current) return;
    isHistoryFreshRef.current = onlyOncePerTurn;
    void queryClient.invalidateQueries({ queryKey: HOME_CHAT_HISTORY_QUERY_KEY });
  };
  const { companyName } = useBranding();
  const isNewAgentPending = isAgentRoute && !props.conversationId && isAgentPending;
  if (isNewAgentPending)
    return (
      <div
        className="flex h-full min-h-0 flex-col bg-surface text-ink dark:bg-bg"
        role="status"
        aria-label="Loading agent chat"
      >
        <div className="mx-auto flex w-full max-w-[46rem] flex-1 flex-col items-center justify-end px-4 pb-10 pt-10 sm:px-6">
          <Skeleton className="h-9 w-56 rounded-lg" />
          <Skeleton className="mt-2 h-5 w-80 max-w-full rounded" />
        </div>
        <div className="mx-auto w-full max-w-[46rem] px-4 pb-6 sm:px-6">
          <Skeleton className="h-[104px] w-full rounded-xl" />
          <div className="mt-3 flex flex-wrap justify-center gap-2">
            <Skeleton className="h-9 w-36 rounded-lg" />
          </div>
        </div>
      </div>
    );

  return (
    <ChatBuildContext.Provider value={buildHost}>
      <ChatSession
        host={workspaceChatSessionHost}
        conversationId={props.conversationId}
        flowVersionId={runtimeFlowVersionId}
        isTemporary={props.isTemporary}
        hasArtifactViewer
        previewId={previewId}
        onPreviewChange={setPreviewId}
        onConversationCreated={handleConversationCreated}
        onConversationMissing={props.onConversationMissing}
        sendBlockedNotice={sendBlockedNotice}
        getModelSelection={() => modelSelectionRef.current}
        getKeepVariables={() => canKeepVariables && keepVariables}
        getDestinations={() =>
          destinationsRef.current.map(({ route, label, section }) => ({
            route,
            label: `${section} › ${label}`,
          }))
        }
        getMentions={() => mentionsRef.current}
        getConnectorTurn={getConnectorTurn}
        events={{
          onReplyStart: () => refreshHistory(true),
          onRunFinished: () => refreshHistory(false),
        }}
        thread={{
          placeholder: isAgentRoute
            ? agent?.name
              ? `Ask ${agent.name}…`
              : "Ask…"
            : `Ask ${companyName ?? "anything"}…`,
          welcome: (
            <HomeChatWelcome
              isSavedChat={!!props.conversationId}
              isTemporary={props.isTemporary}
              agentName={isAgentRoute ? agent?.name : undefined}
              agentDescription={isAgentRoute ? agent?.description : undefined}
              isAgentPending={isAgentPending}
              isAgentUnavailable={isAgentRoute && !isAgentPending && !agent}
            />
          ),
          starters,
          destinations,
          onNavigate: navigate,
          commands,
          mentions,
          onReconnect: reconnect,
          draftKey: props.isTemporary
            ? undefined
            : props.conversationId
              ? `home:${props.conversationId}`
              : HOME_CHAT_NEW_DRAFT_KEY,
          transcribe: dictationEnabled
            ? (audio) => transcribeSpeech(audio, speechModel, props.conversationId)
            : undefined,
          connectors: isAgentChat ? undefined : connectors,
          isConnectorsLoading: areConnectorsLoading,
          composerTools: isRestoringSettings ? (
            <HomeChatComposerToolsSkeleton />
          ) : isAgentChat ? (
            agentModel ? (
              <div className="flex min-w-0 items-center gap-0.5">
                <ModelPicker
                  groups={agentGroups}
                  value={agentModel.key}
                  onChange={() => {}}
                  allowAuto={false}
                  disabled
                  renderIcon={(icon, className) => (
                    <BrandIcon iconPath={icon} className={cn(className, "dark:p-px")} />
                  )}
                />
                {keepVariablesToggle}
              </div>
            ) : (
              <span
                role="alert"
                className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-sm text-ink-2"
              >
                This agent is unavailable.
              </span>
            )
          ) : groups.length > 0 ? (
            <div className="flex min-w-0 items-center gap-0.5">
              <ModelPicker
                groups={groups}
                value={selectedModel?.key ?? null}
                onChange={selectModel}
                allowAuto={false}
                footer={isAdminRoleSelected ? <HomeChatConfigureModelsLink /> : undefined}
                renderIcon={(icon, className) => (
                  <BrandIcon iconPath={icon} className={cn(className, "dark:p-px")} />
                )}
              />
              {selectedModel?.supportsEffort && (
                <ChatEffortPicker value={effort} onChange={selectEffort} />
              )}
              {selectedModel?.supportsWebSearch && (
                <ChatWebSearchToggle value={webSearch} onChange={toggleWebSearch} />
              )}
              {keepVariablesToggle}
            </div>
          ) : (
            areModelsLoaded && !hasUsableModel && <HomeChatNoModelNotice />
          ),
        }}
      />
      {connectorCatalog.dialog?.kind === "connect" && (
        <ConnectorConnectDialog
          connector={connectorCatalog.dialog.connector}
          onOAuthConnect={() => connectorCatalog.startOAuth(connectorCatalog.dialog!.connector)}
          onKeyConnect={(data) =>
            connectorCatalog.saveKey(connectorCatalog.dialog!.connector, data)
          }
          onNoCredentialConnect={() =>
            connectorCatalog.connectWithoutCredential(connectorCatalog.dialog!.connector)
          }
          onClose={() => connectorCatalog.setDialog(null)}
        />
      )}
    </ChatBuildContext.Provider>
  );
};

export const HomeChatThread = (props: HomeChatThreadProps) => (
  <ChatPdfPagesContext.Provider value={HomeChatPdfPages}>
    <HomeChatThreadBody {...props} />
  </ChatPdfPagesContext.Provider>
);
