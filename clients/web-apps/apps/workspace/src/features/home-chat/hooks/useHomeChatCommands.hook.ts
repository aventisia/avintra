import { INLINE_SKILL_RESERVED } from "@avplatform/assistant-chat/skill-tokens";
import { type ChatCommand } from "@avplatform/chat";
import { useUserSessionStore } from "@avplatform/ui/stores";
import {
  ChartBarIcon,
  FileTextIcon,
  FolderOpenIcon,
  GraphIcon,
  LayoutIcon,
  LightningIcon,
  NotePencilIcon,
  TableIcon,
} from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { useNavigate } from "react-router-dom";

import { getSelectableSkillOptions } from "@/features/02-configure/skill-registry/apis/skill-registry.apis";
import { useCurrentSpaceStore } from "@/stores/current-space-store";
import { useEnvironmentStore } from "@/stores/environment-store";

const HOME_CHAT_SKILL_OPTIONS_QUERY_KEY = ["home-chat-skill-options"] as const;

/** The `/` commands offered in the Home composer: live skills, prompt starters, then navigation. */
export const useHomeChatCommands = (input?: {
  /** When set, only these agent-configured skills are offered. */
  agentSkills?: readonly string[];
  /** Agent chats offer no global skills, only the agent's own. */
  isAgentChat?: boolean;
}) => {
  const navigate = useNavigate();
  const tenantId = useUserSessionStore((state) => state.userSession?.tenantId ?? "");
  const userEmail = useUserSessionStore((state) => state.userSession?.email ?? "");
  const spaceId = useCurrentSpaceStore((state) => state.currentSpace?.id ?? "");
  const env = useEnvironmentStore((state) => state.env);
  const skillOptionsQuery = useQuery({
    queryKey: [...HOME_CHAT_SKILL_OPTIONS_QUERY_KEY, tenantId, spaceId, env, userEmail],
    queryFn: getSelectableSkillOptions,
    enabled: Boolean(tenantId),
    staleTime: 60_000,
  });
  return useMemo<ChatCommand[]>(
    () => [
      ...(skillOptionsQuery.data?.data ?? [])
        .filter((option) => !INLINE_SKILL_RESERVED.includes(option.value))
        .filter(
          (option) => !input?.isAgentChat || (input?.agentSkills ?? []).includes(option.value),
        )
        .map((option) => ({
          id: option.value,
          description: option.description || `Use the ${option.label} skill`,
          icon: LightningIcon,
          prompt: `/${option.value} `,
        })),
      ...(input?.isAgentChat
        ? []
        : [
            {
              id: "table",
              description: "Make a CSV table",
              icon: TableIcon,
              prompt: "Make a CSV table of ",
            },
            {
              id: "chart",
              description: "Draw a chart",
              icon: ChartBarIcon,
              prompt: "Draw a chart of ",
            },
            {
              id: "page",
              description: "Build an HTML page",
              icon: LayoutIcon,
              prompt: "Build an HTML page that ",
            },
            {
              id: "diagram",
              description: "Draw an SVG diagram",
              icon: GraphIcon,
              prompt: "Draw an SVG diagram of ",
            },
            {
              id: "doc",
              description: "Write a Markdown document",
              icon: FileTextIcon,
              prompt: "Write a Markdown document about ",
            },
          ]),
      {
        id: "new",
        description: "Start a new chat",
        icon: NotePencilIcon,
        run: () => navigate("/"),
      },
      {
        id: "files",
        description: "Open your files",
        icon: FolderOpenIcon,
        run: () => navigate("/assist/artifacts"),
      },
    ],
    [navigate, skillOptionsQuery.data, input?.agentSkills, input?.isAgentChat],
  );
};
