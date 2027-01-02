import { type ChatBuildHost } from "@avplatform/chat";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { getAutomationBuildAvailability } from "../apis/automation-builder.apis";
import { HomeChatBuildResult } from "../components/HomeChatBuildResult.ee";
import { AUTOMATION_BUILD_AVAILABILITY_QUERY_KEY } from "../constants/automation-build.constant";

type UseHomeChatBuildParams = {
  /** Only a saved chat without an agent can create automations. */
  isBuildChat: boolean;
  isSandboxAvailable: boolean;
  isSandboxKnown: boolean;
  model?: { provider: string; modelId: string } | null;
};

/** What a Home chat's Blueprint cards offer this user with the picked model. */
export const useHomeChatBuild = ({
  isBuildChat,
  isSandboxAvailable,
  isSandboxKnown,
  model,
}: UseHomeChatBuildParams): ChatBuildHost | null => {
  const userId = useUserSessionStore((state) => state.userSession?.email ?? "");
  const roles = useUserSessionStore((state) => state.userSession?.userRoles.join() ?? "");
  const { data } = useQuery({
    queryKey: [...AUTOMATION_BUILD_AVAILABILITY_QUERY_KEY, userId, roles],
    queryFn: getAutomationBuildAvailability,
    enabled: isBuildChat,
    retry: false,
  });

  const isAllowedModel = !!data?.models.some(
    (allowed) =>
      allowed.provider === model?.provider.toLowerCase() &&
      allowed.model === model?.modelId.toLowerCase(),
  );
  const notice = !data
    ? undefined
    : !data.canCreate
      ? (data.reason ?? undefined)
      : isSandboxKnown && !isSandboxAvailable
        ? "Creating automations needs the code sandbox, which is off here."
        : model && !isAllowedModel
          ? `To create this, switch the model to ${data.models.map((entry) => entry.name).join(" or ")}.`
          : undefined;
  const canCreate = !!data?.canCreate && isSandboxAvailable && isAllowedModel;

  return useMemo(
    () => (isBuildChat ? { canCreate, notice, Result: HomeChatBuildResult } : null),
    [isBuildChat, canCreate, notice],
  );
};
