import { INLINE_SKILL_RESERVED } from "@avplatform/assistant-chat/skill-tokens";
import { type ChatCommand } from "@avplatform/chat";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { FolderOpenIcon, LightningIcon, NotePencilIcon } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { useNavigate } from "react-router-dom";

import { getSelectableSkillOptions } from "@/features/02-configure/skill-registry/apis/skill-registry.apis";
import { useCurrentSpaceStore } from "@/stores/current-space-store";
import { useEnvironmentStore } from "@/stores/environment-store";

const HOME_CHAT_SKILL_OPTIONS_QUERY_KEY = ["home-chat-skill-options"] as const;

/** The `/` commands offered in the Home composer: live skills first, then navigation. */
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
