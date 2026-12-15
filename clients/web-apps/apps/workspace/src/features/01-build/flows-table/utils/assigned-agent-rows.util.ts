import { FlowTypesEnum } from "@avplatform/ui/enums/flow-types-enum";

import { AgentsAssistDto } from "@/features/04-assist/my-agents";
import { AssistChatDto } from "@/features/04-assist/my-chats/dtos/assist-chat.dto";
import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

import { AccessTypeEnum } from "../constants/access-type-enum";
import { AgentRow, AgentRun } from "../types/agent-row.type";

const isChatOrVoice = (type: string | undefined) =>
  type === FlowTypesEnum.ChatAgent || type === FlowTypesEnum.VoiceAgent;

const toAutomationRun = (agent: AgentsAssistDto): AgentRun => ({
  kind: "automation",
  versionId: agent.id,
  versionNumber: agent.versionNumber,
  status: agent.status,
  jobId: agent.jobId,
  supportedPlatform: agent.supportedPlatform,
});

const toChatVoiceRun = (agent: AssistChatDto): AgentRun => ({
  kind: agent.flowType === FlowTypesEnum.VoiceAgent ? "voice" : "chat",
  versionId: agent.id,
  versionNumber: agent.versionNumber,
  languageModel: agent.languageModel || undefined,
});

type AssignedRowOptions = {
  id: string;
  type: FlowTypesEnum;
  name: string;
  description?: string;
  versionNumber: number;
  run: AgentRun;
  lastModifiedOn?: Date;
  supportedPlatform?: string;
  aiModels?: string[];
  queues?: AgentRow["queues"];
};

const toAssignedRow = ({
  id,
  type,
  name,
  description,
  versionNumber,
  run,
  lastModifiedOn,
  supportedPlatform,
  aiModels,
  queues,
}: AssignedRowOptions): AgentRow => ({
  id,
  type,
  name,
  description,
  versionNumber,
  isPublished: false,
  isArchived: false,
  isDisabled: false,
  supportedPlatform,
  accessType: AccessTypeEnum.View,
  accessLevel: ResourceAccessTypeEnum.View,
  isTenantWideAccess: false,
  lastModifiedOn,
  aiModels,
  queues,
  run,
  hasStudioLink: false,
});

type BuildAssignedRowsOptions = {
  assignedAgents: AgentsAssistDto[];
  sharedChatAgents: AssistChatDto[];
};

/**
 * Rows of the Assigned section: one per automation version assigned to the user's machines
 * and one per chat/voice version shared with them. Every row is a version with no flow record, so
 * it has no Studio link, folder or Build access level.
 */
export const buildAssignedRows = ({
  assignedAgents,
  sharedChatAgents,
}: BuildAssignedRowsOptions): AgentRow[] => {
  const rows = new Map<string, AgentRow>();

  assignedAgents.forEach((agent) => {
    if (isChatOrVoice(agent.type)) return;

    rows.set(
      agent.id,
      toAssignedRow({
        id: agent.id,
        type: agent.type as FlowTypesEnum,
        name: agent.name,
        description: agent.description,
        versionNumber: agent.versionNumber,
        run: toAutomationRun(agent),
        lastModifiedOn: agent.lastModifiedOn,
        supportedPlatform: agent.supportedPlatform,
        aiModels: agent.aiModels,
        queues: agent.queues,
      }),
    );
  });

  sharedChatAgents.forEach((agent) => {
    rows.set(
      agent.id,
      toAssignedRow({
        id: agent.id,
        type: agent.flowType,
        name: agent.name,
        description: agent.description ?? undefined,
        versionNumber: agent.versionNumber,
        run: toChatVoiceRun(agent),
        lastModifiedOn: agent.lastModifiedOn ? new Date(agent.lastModifiedOn) : undefined,
      }),
    );
  });

  return [...rows.values()];
};
