import { SparkleIcon } from "@phosphor-icons/react";

import { type ChatStarterGroup } from "../components/ChatStarters";

/** An agent's suggested actions as one starter group; blank and repeated actions are dropped. */
export const toSuggestedActionStarters = (
  actions: readonly (string | null | undefined)[] | undefined,
): ChatStarterGroup[] => {
  const prompts = [...new Set((actions ?? []).map((action) => action?.trim()).filter(Boolean))];
  return prompts.length
    ? [{ label: "Suggested actions", icon: SparkleIcon, prompts: prompts as string[] }]
    : [];
};
