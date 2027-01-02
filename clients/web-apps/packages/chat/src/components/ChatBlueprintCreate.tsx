import { useAui, useAuiState } from "@assistant-ui/react";
import { Button } from "@avplatform/ui/buttons";
import { useContext, useMemo } from "react";

import { ChatBuildContext, type ChatBuildHost } from "../constants/chat-build.constant";
import { type ChatBlueprint, readBlueprintState } from "../utils/chat-intent.util";

const Note = ({ children }: { children: string }) => (
  <p className="text-sm leading-5 text-muted-foreground">{children}</p>
);

const CreateAction = ({ blueprint, host }: { blueprint: ChatBlueprint; host: ChatBuildHost }) => {
  const aui = useAui();
  const messages = useAuiState((s) => s.thread.messages);
  const messageId = useAuiState((s) => s.message.id);
  const isRunning = useAuiState((s) => s.thread.isRunning);
  const { isNewest, isBuilt, makesAnother } = useMemo(
    () => readBlueprintState(messages, messageId, blueprint),
    [messages, messageId, blueprint],
  );

  if (!isBuilt && (!isNewest || (!host.canCreate && !host.notice))) return null;

  const create = () =>
    aui.thread().append({
      role: "user",
      content: [{ type: "text", text: `Create this automation: ${blueprint.title}` }],
      runConfig: { custom: { buildBlueprint: JSON.stringify(blueprint) } },
    });

  return (
    <div
      data-chat-print-hide
      className="flex flex-wrap items-center gap-3 border-t border-line px-4 py-3"
    >
      {isBuilt ? (
        <Note>Created from this plan.</Note>
      ) : blueprint.type && blueprint.type !== "automation" ? (
        <Note>Create this kind of agent under Build, then Agents.</Note>
      ) : !host.canCreate ? (
        <Note>{host.notice!}</Note>
      ) : (
        <>
          <Button size="sm" disabled={isRunning} onClick={create}>
            Create
          </Button>
          {makesAnother && <Note>This makes a second automation; the first stays as it is.</Note>}
        </>
      )}
    </div>
  );
};

/** The Create row of a Blueprint, in chats that can create automations. */
export const ChatBlueprintCreate = ({ blueprint }: { blueprint: ChatBlueprint }) => {
  const host = useContext(ChatBuildContext);
  return host ? <CreateAction blueprint={blueprint} host={host} /> : null;
};
