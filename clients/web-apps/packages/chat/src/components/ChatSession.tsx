import { AssistantRuntimeProvider } from "@assistant-ui/react";
import { useState } from "react";

import { useChatArtifacts } from "../hooks/useChatArtifacts.hook";
import { type ChatRuntimeInput, useChatRuntime } from "../hooks/useChatRuntime.hook";
import { ChatPreviewPanel } from "./ChatPreviewPanel";
import { ChatThread, type ChatThreadProps } from "./ChatThread";

export type ChatSessionProps = Omit<ChatRuntimeInput, "onSuggestions"> & {
  /** What the thread shows; files and suggestions come from the session. */
  thread?: Omit<ChatThreadProps, "files" | "suggestions">;
  /** Opens reply files in a viewer beside the thread, and keeps their versions. */
  hasArtifactViewer?: boolean;
  /** The open file, when the host keeps it somewhere else, such as the URL. */
  previewId?: string | null;
  onPreviewChange?: (id: string | null) => void;
};

/**
 * One chat: the runtime, the thread with its composer, and optionally the file viewer.
 * Every place chat runs mounts this, and the host supplies where conversations are
 * stored and which parts of the thread are on.
 */
export const ChatSession = ({
  thread,
  hasArtifactViewer = false,
  previewId: controlledPreviewId,
  onPreviewChange,
  events,
  ...runtimeInput
}: ChatSessionProps) => {
  const [localPreviewId, setLocalPreviewId] = useState<string | null>(null);
  const previewId = controlledPreviewId === undefined ? localPreviewId : controlledPreviewId;
  const setPreviewId = onPreviewChange ?? setLocalPreviewId;
  const [suggestions, setSuggestions] = useState<readonly string[]>([]);

  const artifacts = useChatArtifacts(
    runtimeInput.host,
    runtimeInput.conversationId,
    previewId,
    setPreviewId,
    hasArtifactViewer,
  );
  const runtime = useChatRuntime({
    ...runtimeInput,
    onSuggestions: setSuggestions,
    events: {
      ...events,
      onReplyComplete: (text) => {
        if (hasArtifactViewer) artifacts.refreshAfterReply(text);
        events?.onReplyComplete?.(text);
      },
    },
  });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <div className="flex h-full min-h-0">
        <div className="min-w-0 flex-1">
          <ChatThread
            {...thread}
            suggestions={suggestions}
            files={hasArtifactViewer ? artifacts.handlers : undefined}
          />
        </div>
        {artifacts.panel && <ChatPreviewPanel {...artifacts.panel} />}
      </div>
    </AssistantRuntimeProvider>
  );
};
