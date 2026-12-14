import { FlowTypesEnum } from "@avplatform/ui/enums";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import type { AgentTableDto } from "../dtos/agent-table.dto";

export type ManagerAgentOption = {
  id: string;
  name: string;
};

/** Backend publish-validation limit for selected manager agents. */
export const MAX_MANAGER_TARGETS = 5;

/** Published Voice agents, other than the current one, from the published-agent list. */
export const getPublishedVoiceAgentOptions = (
  agents: AgentTableDto[] | undefined,
  currentFlowId: string,
): ManagerAgentOption[] => {
  const options = new Map<string, ManagerAgentOption>();
  for (const agent of agents ?? []) {
    if (
      agent.type !== FlowTypesEnum.VoiceAgent ||
      !agent.refId ||
      agent.refId === currentFlowId ||
      agent.isPublished !== true ||
      agent.isArchived ||
      options.has(agent.refId)
    ) {
      continue;
    }
    options.set(agent.refId, { id: agent.refId, name: agent.name ?? agent.refId });
  }
  return [...options.values()].sort((first, second) => first.name.localeCompare(second.name));
};

/** Published Voice agent options whose names contain the typed search text, ignoring case. */
export const filterManagerAgentOptions = (
  options: ManagerAgentOption[],
  query: string,
): ManagerAgentOption[] => {
  const normalizedQuery = query.trim().toLowerCase();
  return normalizedQuery
    ? options.filter((option) => option.name.toLowerCase().includes(normalizedQuery))
    : options;
};

/** The selected manager ids, reading the legacy single id when the array is absent. */
export const normalizeManagerTargets = (value: unknown, legacyValue?: unknown): string[] => {
  const targets = Array.isArray(value)
    ? value
        .filter((id): id is string => typeof id === "string" && id.trim().length > 0)
        .map((id) => id.trim())
    : [];
  const unique = [...new Set(targets)];
  if (unique.length > 0) return unique.slice(0, MAX_MANAGER_TARGETS);

  const legacy = typeof legacyValue === "string" ? legacyValue.trim() : "";
  return legacy ? [legacy] : [];
};

/** Mirrors the selected manager ids into the legacy single-target key on save. */
export const syncManagerAgents = (values: Record<string, unknown>): void => {
  const targets = normalizeManagerTargets(
    values[VOICE_FIELDS.managerAgents],
    values[VOICE_FIELDS.managerAgent],
  );
  values[VOICE_FIELDS.managerAgents] = targets;
  values[VOICE_FIELDS.managerAgent] = targets[0] ?? "";
};

/** Adds one manager to the selected set, ignoring duplicates and the cap. */
export const addManagerTarget = (targets: string[], id: string): string[] =>
  !id || targets.includes(id) || targets.length >= MAX_MANAGER_TARGETS ? targets : [...targets, id];

/** Removes one manager from the selected set. */
export const removeManagerTarget = (targets: string[], id: string): string[] =>
  targets.filter((target) => target !== id);

/** Replaces one selected manager, ignoring a duplicate or an invalid index. */
export const replaceManagerTarget = (targets: string[], index: number, id: string): string[] => {
  if (!id || index < 0 || index >= targets.length || targets.includes(id)) return targets;
  const next = [...targets];
  next[index] = id;
  return next;
};

/** Stored manager ids that no longer resolve to a pickable option. */
export const getStaleManagerIds = (options: ManagerAgentOption[], targets: string[]): string[] => {
  const available = new Set(options.map((option) => option.id));
  return targets.filter((id) => !available.has(id));
};

/** One stored manager id's display name, falling back to the id. */
export const getManagerAgentName = (options: ManagerAgentOption[], id: string): string =>
  options.find((option) => option.id === id)?.name ?? id;
