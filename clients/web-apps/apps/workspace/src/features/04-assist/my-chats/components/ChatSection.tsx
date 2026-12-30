import {
  ChatKeepVariablesToggle,
  ChatSession,
  ChatWelcome,
  toSuggestedActionStarters,
} from "@avplatform/chat";
import { Separator } from "@avplatform/ui";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
import { useSandboxAvailability } from "@avplatform/ui/hooks";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { Tooltip } from "@avplatform/ui/tooltip";
import { ArchiveIcon, ArrowLeftIcon, NotePencilIcon } from "@phosphor-icons/react";
import { useMemo } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useShallow } from "zustand/react/shallow";

import { workspaceChatSessionHost } from "@/features/04-assist/workspace-chat/utils/workspace-chat-session-host.util";
import { useHomeChatAgent, useKeepVariables } from "@/features/home-chat";
import { useIsMobile } from "@/hooks/useIsMobile";

import { EXTERNAL_CHATS_BASE } from "../constants/external-chats-route.constant";
import { useArchiveConversationMutation } from "../hooks/useArchiveConversationMutation";
import { useChatSessionKey } from "../hooks/useChatSessionKey.hook";
import { useFetchChatAgents } from "../hooks/useFetchChatAgents";
import { AgentIcon } from "./chat-agents-list/AgentIcon";

type LayoutMode = "page" | "popover";

export default function ChatSection({ mode = "page" }: { mode?: LayoutMode }) {
  const isMobile = useIsMobile();

  const layoutMode = mode === "popover" || isMobile ? "stacked" : "split";

  const { flowVersionId, conversationId } = useParams();

  const navigate = useNavigate();

  const { sessionKey, markAllocated } = useChatSessionKey(flowVersionId, conversationId);

  const { mutate: archiveConversation } = useArchiveConversationMutation();

  /**
   * Subscribe to the chat agents query cache.
   * This component will rerender whenever these queries are invalidated/refetched.
   */
  const { active, archived } = useFetchChatAgents();

  const activeAgents = active.data;

  const archivedAgents = archived.data;

  /**
   * Find the current flow data from either agent list.
   */
  const flowData = useMemo(() => {
    return (
      activeAgents?.data?.find((item) => item.id === flowVersionId) ||
      archivedAgents?.data?.find((item) => item.id === flowVersionId)
    );
  }, [activeAgents, archivedAgents, flowVersionId]);

  /**
   * Check whether the current conversation is archived.
   */
  const isArchived = useMemo(() => {
    if (!flowVersionId || !conversationId) {
      return false;
    }

    return (
      archivedAgents?.data
        ?.find((item) => item.id === flowVersionId)
        ?.conversations?.find((c) => c.id === conversationId)?.status === "Archived"
    );
  }, [archivedAgents, flowVersionId, conversationId]);

  /**
   * Derived agent metadata for display.
   */
  const agentMeta = useMemo(
    () => ({
      name: flowData?.name ?? "",
      description: flowData?.description ?? "",
      version: flowData?.versionNumber ?? 0,
    }),
    [flowData],
  );

  const { userSession } = useUserSessionStore(
    useShallow((state) => ({
      userSession: state.userSession,
    })),
  );

  /**
   * Seed the VoiceAgent introduction as the first assistant message when the AI
   * speaks first. The history adapter keeps it visible only while the
   * conversation has no persisted messages, so it plays once per conversation.
   */
  const initialMessages = useMemo(() => {
    const introduction = flowData?.voiceIntroduction?.trim();

    if (flowData?.firstSpeaker !== "ai" || !introduction) return [];

    return [{ role: "assistant" as const, content: introduction }];
  }, [flowData?.firstSpeaker, flowData?.voiceIntroduction]);

  const { agent } = useHomeChatAgent(flowVersionId);
  const { isAvailable: isSandboxAvailable } = useSandboxAvailability();
  const { keepVariables, setKeepVariables, keepForCreatedChat } = useKeepVariables(conversationId);
  const canKeepVariables = isSandboxAvailable && !!agent?.runsPython;

  /**
   * Navigate to a fresh conversation thread.
   * Removing the conversation ID must also reset the assistant runtime.
   */
  const handleNewConversation = () => {
    if (!flowVersionId) return;

    navigate(`${EXTERNAL_CHATS_BASE}/${flowVersionId}`, {
      replace: true,
    });
  };

  /**
   * Handle a newly allocated conversation.
   */
  const handleAllocation = (newId: string) => {
    keepForCreatedChat(newId);
    markAllocated(newId);
    navigate(`${EXTERNAL_CHATS_BASE}/${flowVersionId}/${newId}`, {
      replace: true,
    });
  };

  return (
    <div className="flex flex-col h-full w-full">
      {/* HEADER */}
      <div className="px-3 h-16 min-h-16 max-h-16 border-b border-line flex items-center justify-between">
        <div className="flex items-center gap-3 justify-center">
          {/* MOBILE BACK BUTTON */}
          {layoutMode === "stacked" && (
            <Button
              variant="ghost"
              size="icon7"
              className="mr-1"
              onClick={() => navigate(mode === "popover" ? EXTERNAL_CHATS_BASE : "/")}
            >
              <ArrowLeftIcon className="h-4 w-4" />
            </Button>
          )}

          {/* AGENT INFO */}
          <AgentIcon active />

          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-ink">{agentMeta.name}</span>

              <Badge variant="outline" className="tabular-nums">
                v{agentMeta.version}
              </Badge>
            </div>

            <p className="text-xs text-muted-foreground mt-0.5 line-clamp-1 pr-2">
              {agentMeta.description}
            </p>
          </div>
        </div>

        {/* ACTIONS */}
        {conversationId && !isArchived && (
          <div className="flex flex-row-reverse items-center gap-1 justify-center">
            <Tooltip content="New conversation">
              <Button variant="ghost" size="icon7" onClick={handleNewConversation}>
                <NotePencilIcon className="h-4 w-4" />
              </Button>
            </Tooltip>

            <Separator orientation="vertical" className="h-5 w-[0.5px]" />

            <Tooltip content="Archive conversation">
              <Button
                variant="ghost"
                size="icon7"
                onClick={() => {
                  if (conversationId) {
                    archiveConversation(conversationId);
                  }
                }}
              >
                <ArchiveIcon className="h-4 w-4" />
              </Button>
            </Tooltip>
          </div>
        )}
      </div>

      {/* CHAT */}
      <div className="h-[calc(100%-4rem)] w-full">
        <ChatSession
          key={`${sessionKey}-${flowData ? "agent" : "pending"}`}
          host={workspaceChatSessionHost}
          conversationId={conversationId}
          flowVersionId={flowVersionId}
          initialMessages={conversationId ? undefined : initialMessages}
          hasArtifactViewer
          onConversationCreated={handleAllocation}
          onConversationMissing={handleNewConversation}
          getKeepVariables={() => canKeepVariables && keepVariables}
          thread={{
            readOnly: isArchived,
            placeholder: agentMeta.name ? `Ask ${agentMeta.name}…` : "Message",
            welcome: (
              <ChatWelcome
                title={`Hello${userSession?.firstName ? `, ${userSession.firstName}` : ""}`}
                description={agentMeta.description || undefined}
              />
            ),
            starters: toSuggestedActionStarters(flowData?.defaultActions),
            draftKey: `external:${flowVersionId}:${conversationId ?? "new"}`,
            composerTools: canKeepVariables && (
              <ChatKeepVariablesToggle value={keepVariables} onChange={setKeepVariables} />
            ),
          }}
        />
      </div>
    </div>
  );
}
