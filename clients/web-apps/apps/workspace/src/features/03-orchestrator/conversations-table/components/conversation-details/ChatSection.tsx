import { ChatSession, toThreadMessages } from "@avplatform/chat";
import { Badge } from "@avplatform/ui/badge";

import { AgentIcon } from "@/features/04-assist/my-chats/components/chat-agents-list/AgentIcon";
import { workspaceChatSessionHost } from "@/features/04-assist/workspace-chat/utils/workspace-chat-session-host.util";

import { AdminConversationDto } from "../../dtos/conversations-table-dto";

export default function ChatSection({ data }: { data: AdminConversationDto }) {
  // Persisted rows are grouped and their structured content (skills, tool
  // calls, approvals) is rebuilt from the recorded frame transcript.
  const messages = toThreadMessages(data?.messages ?? []);

  return (
    <div className="flex flex-col h-full w-full">
      <div className="px-3 h-16 min-h-16 max-h-16 border-b flex items-center justify-between">
        <div className="flex items-center gap-3 justify-center">
          {/* Icon */}
          <AgentIcon active />
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2">
              <span className={"text-sm font-semibold"}>{data.flowName}</span>
              <Badge variant="outline">v{data.versionNumber}</Badge>
            </div>
          </div>
        </div>
      </div>

      <div className="h-[calc(100%-4rem)] w-full">
        <ChatSession
          host={workspaceChatSessionHost}
          initialMessages={messages}
          thread={{ readOnly: true }}
        />
      </div>
    </div>
  );
}
