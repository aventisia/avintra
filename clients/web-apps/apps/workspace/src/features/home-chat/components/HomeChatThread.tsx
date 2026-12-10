import { AssistantRuntimeProvider } from "@assistant-ui/react";
import { type ChatModelSelection } from "@avplatform/assistant-chat";
import {
  type ChatEffort,
  ChatEffortPicker,
  ChatModelPicker,
  ChatThread,
  ChatWebSearchToggle,
  toDataUrl,
} from "@avplatform/chat";
import { useBranding, useShowAlertHandler } from "@avplatform/ui/hooks";
import { useBaseLayoutStore, useUserSessionStore } from "@avplatform/ui/stores";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import { BrandIcon } from "@/components/brand-icon/BrandIcon";
import { ROLE_TA } from "@/constants/roles";
import {
  createChatArtifact,
  getChatArtifact,
} from "@/features/04-assist/workspace-chat/apis/workspace-chat.apis";
import { useChatArtifactText } from "@/features/04-assist/workspace-chat/hooks/useChatArtifactText.hook";

import { getConversation, updateLandingConversationSettings } from "../apis/conversation.apis";
import { transcribeSpeech } from "../apis/speech.apis";
import {
  HOME_CHAT_CONVERSATION_QUERY_KEY,
  HOME_CHAT_FILES_QUERY_KEY,
  HOME_CHAT_FILE_QUERY_KEY,
  HOME_CHAT_NEW_DRAFT_KEY,
} from "../constants/home-chat.constant";
import { useHomeChatCommands } from "../hooks/useHomeChatCommands.hook";
import { useHomeChatDestinations } from "../hooks/useHomeChatDestinations.hook";
import { useHomeChatFiles } from "../hooks/useHomeChatFiles.hook";
import { useHomeChatMentions } from "../hooks/useHomeChatMentions.hook";
import { useHomeChatModels } from "../hooks/useHomeChatModels.hook";
import { useHomeChatRuntime } from "../hooks/useHomeChatRuntime.hook";
import { useHomeChatStarters } from "../hooks/useHomeChatStarters.hook";
import {
  type HomeChatComposerPreferences,
  getHomeChatComposerPreferences,
  getHomeChatRememberedSettings,
  resolveHomeChatModel,
  saveHomeChatComposerPreferences,
} from "../utils/home-chat-model-preference.util";
import { HomeChatComposerToolsSkeleton } from "./HomeChatComposerToolsSkeleton";
import { HomeChatConfigureModelsLink } from "./HomeChatConfigureModelsLink";
import { HomeChatModelsErrorNotice } from "./HomeChatModelsErrorNotice";
import { HomeChatNoModelNotice } from "./HomeChatNoModelNotice";
import { HomeChatPreview } from "./HomeChatPreview";
import { HomeChatWelcome } from "./HomeChatWelcome";

const PREVIEW_PARAM = "file";

type HomeChatThreadProps = {
  conversationId?: string;
  isTemporary?: boolean;
  onConversationCreated: (conversationId: string) => void;
  onConversationMissing: () => void;
};

/** One Home conversation, from its first message or its saved history. */
export const HomeChatThread = (props: HomeChatThreadProps) => {
  const {
    models,
    groups,
    speechModel,
    hasUsableModel,
    isSuccess: areModelsLoaded,
    isError: haveModelsFailed,
    refetch: refetchModels,
  } = useHomeChatModels();
  const tenantId = useUserSessionStore((state) => state.userSession?.tenantId ?? "");
  const userEmail = useUserSessionStore((state) => state.userSession?.email ?? "");
  const isAdminRoleSelected = useBaseLayoutStore((state) => state.selectedRoles.includes(ROLE_TA));
  const [preferences] = useState(() => getHomeChatComposerPreferences(tenantId, userEmail));
  const [pickedModelKey, setPickedModelKey] = useState<string | null>(preferences.modelKey);
  const [effort, setEffort] = useState<ChatEffort | null>(preferences.effort);
  const [webSearch, setWebSearch] = useState(preferences.webSearch);
  const selectedModel = resolveHomeChatModel(models, pickedModelKey, preferences.modelKey);
  const pickedBeforeLoadRef = useRef({ model: false, effort: false, webSearch: false });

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
  useEffect(() => {
    if (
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
    isRestorable,
    hasAppliedSettings,
    areModelsLoaded,
    models,
    conversationQuery.data,
    conversationQuery.isFetchedAfterMount,
    conversationQuery.isError,
  ]);
  const isRestoringSettings =
    isRestorable && !hasAppliedSettings && !conversationQuery.isError && !haveModelsFailed;

  const modelSelectionRef = useRef<ChatModelSelection | null>(null);
  modelSelectionRef.current = selectedModel
    ? {
        provider: selectedModel.provider,
        model: selectedModel.modelId,
        reasoningEffort: (selectedModel.supportsEffort && effort) || undefined,
        webSearch: (selectedModel.supportsWebSearch && webSearch) || undefined,
      }
    : null;
  const rememberPreferences = (next: HomeChatComposerPreferences) =>
    saveHomeChatComposerPreferences(tenantId, userEmail, next);
  const persistSettings = (
    model: { provider: string; modelId: string } | undefined,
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
  const starters = useHomeChatStarters(destinations);
  const mentions = useHomeChatMentions();
  const mentionsRef = useRef(mentions);
  mentionsRef.current = mentions;
  const navigate = useNavigate();
  const commands = useHomeChatCommands();

  const [searchParams, setSearchParams] = useSearchParams();
  const previewId = searchParams.get(PREVIEW_PARAM);
  const setPreviewId = (id: string | null) =>
    setSearchParams(
      (params) => {
        if (id) params.set(PREVIEW_PARAM, id);
        else params.delete(PREVIEW_PARAM);
        return params;
      },
      { replace: true },
    );
  const files = useHomeChatFiles(props.conversationId, setPreviewId);
  const preview = useQuery({
    queryKey: [...HOME_CHAT_FILE_QUERY_KEY, previewId],
    queryFn: async () => (await getChatArtifact(previewId!)).data,
    enabled: !!previewId,
  });
  const previewFile = preview.data && {
    name: preview.data.name,
    contentType: preview.data.contentType,
    sizeBytes: preview.data.sizeBytes,
    url: preview.data.blobPath.startsWith("data:") ? preview.data.blobPath : null,
  };
  const previewVersions = useMemo(
    () =>
      preview.data
        ? files.artifacts
            .filter(
              (artifact) =>
                artifact.conversationId === preview.data!.conversationId &&
                artifact.name === preview.data!.name,
            )
            .map((artifact) => ({ id: artifact.id, versionNumber: artifact.versionNumber }))
        : [],
    [files.artifacts, preview.data],
  );

  const [suggestions, setSuggestions] = useState<readonly string[]>([]);
  const runtime = useHomeChatRuntime({
    ...props,
    getModelSelection: () => modelSelectionRef.current,
    getDestinations: () =>
      destinationsRef.current.map(({ route, label, section }) => ({
        route,
        label: `${section} › ${label}`,
      })),
    getMentions: () => mentionsRef.current,
    onReplyComplete: files.refreshAfterReply,
    onSuggestions: setSuggestions,
  });
  const { companyName } = useBranding();
  const queryClient = useQueryClient();
  const loadVersionText = useChatArtifactText(HOME_CHAT_FILE_QUERY_KEY);
  const [isSavingVersion, setIsSavingVersion] = useState(false);
  const { showCustomAlertDialog } = useShowAlertHandler();

  const saveVersion = async (body: string) => {
    const current = preview.data;
    if (!current || isSavingVersion) return;
    if (new Blob([body]).size > 10 * 1024 * 1024) {
      showCustomAlertDialog({
        isDestructive: false,
        title: "File too large",
        description: "Each file must be 10 MB or smaller.",
        confirmBtnText: "OK",
        confirmActionFn: () => {},
      });
      return;
    }
    setIsSavingVersion(true);
    try {
      const saved = await createChatArtifact({
        conversationId: current.conversationId,
        name: current.name,
        contentType: current.contentType,
        sizeBytes: new Blob([body]).size,
        blobPath: toDataUrl(current.contentType, body),
        sourceArtifact: null,
        origin: "Generated",
      });
      await queryClient.invalidateQueries({ queryKey: HOME_CHAT_FILES_QUERY_KEY });
      setPreviewId(saved.data.id);
    } catch {
      showCustomAlertDialog({
        isDestructive: false,
        title: "Version not saved",
        description: "The edited file could not be saved. Try again.",
        confirmBtnText: "OK",
        confirmActionFn: () => {},
      });
    } finally {
      setIsSavingVersion(false);
    }
  };

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <div className="flex h-full min-h-0">
        <div className="min-w-0 flex-1">
          <ChatThread
            placeholder={`Ask ${companyName ?? "anything"}…`}
            welcome={
              <HomeChatWelcome
                isSavedChat={!!props.conversationId}
                isTemporary={props.isTemporary}
              />
            }
            starters={starters}
            suggestions={suggestions}
            destinations={destinations}
            onNavigate={navigate}
            files={files.handlers}
            commands={commands}
            mentions={mentions}
            draftKey={
              props.isTemporary
                ? undefined
                : props.conversationId
                  ? `home:${props.conversationId}`
                  : HOME_CHAT_NEW_DRAFT_KEY
            }
            transcribe={(audio) => transcribeSpeech(audio, speechModel, props.conversationId)}
            composerTools={
              isRestoringSettings ? (
                <HomeChatComposerToolsSkeleton />
              ) : haveModelsFailed ? (
                <HomeChatModelsErrorNotice onRetry={() => void refetchModels()} />
              ) : groups.length > 0 ? (
                <div className="flex min-w-0 items-center gap-0.5">
                  <ChatModelPicker
                    groups={groups}
                    value={selectedModel?.key ?? null}
                    onChange={selectModel}
                    allowAuto={false}
                    footer={isAdminRoleSelected ? <HomeChatConfigureModelsLink /> : undefined}
                    renderIcon={(icon, className) => (
                      <BrandIcon iconPath={icon} className={className} />
                    )}
                  />
                  {selectedModel?.supportsEffort && (
                    <ChatEffortPicker value={effort} onChange={selectEffort} />
                  )}
                  {selectedModel?.supportsWebSearch && (
                    <ChatWebSearchToggle value={webSearch} onChange={toggleWebSearch} />
                  )}
                </div>
              ) : (
                areModelsLoaded && !hasUsableModel && <HomeChatNoModelNotice />
              )
            }
          />
        </div>
        {previewId && (
          <HomeChatPreview
            file={previewFile ?? null}
            versions={previewVersions}
            activeVersionId={previewId}
            onSelectVersion={setPreviewId}
            onSaveVersion={saveVersion}
            isSavingVersion={isSavingVersion}
            loadVersionText={loadVersionText}
            isLoading={preview.isLoading}
            onClose={() => setPreviewId(null)}
          />
        )}
      </div>
    </AssistantRuntimeProvider>
  );
};
