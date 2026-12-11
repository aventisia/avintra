import { FlowTypesEnum } from "@avplatform/ui/enums/flow-types-enum";
import { useQuery } from "@tanstack/react-query";

import type { AgentsTableDto } from "@/features/03-orchestrator/agents-table/dtos/agents-table-dto";

import { getPublishedAgents } from "../../agents-table/apis/agents-table-apis";

const latestPublishedVersions = (agents: AgentsTableDto[]): AgentsTableDto[] => {
  const latestByFlow = new Map<string, AgentsTableDto>();
  for (const agent of agents) {
    if (agent.type !== FlowTypesEnum.VoiceAgent) continue;
    const current = latestByFlow.get(agent.refId);
    if (!current || agent.versionNumber > current.versionNumber)
      latestByFlow.set(agent.refId, agent);
  }
  return [...latestByFlow.values()].sort((left, right) =>
    (left.name ?? "").localeCompare(right.name ?? ""),
  );
};

/** Fetches the latest published version of every VoiceAgent flow. */
export const useFetchPublishedVoiceAgents = () => {
  const { data, isError, isLoading } = useQuery({
    queryKey: ["published-voice-agents"],
    queryFn: getPublishedAgents,
    staleTime: 5 * 60 * 1000,
  });

  return { agents: latestPublishedVersions(data?.data ?? []), isError, isLoading };
};
