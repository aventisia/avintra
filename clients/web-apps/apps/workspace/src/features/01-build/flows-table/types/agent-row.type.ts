import { FlowsTableDto } from "../dtos/flows-table-dto";

/** What running a row does: a job for an automation agent, a chat or a voice session otherwise. */
export type AgentRunKind = "automation" | "chat" | "voice";

/** Run action of a row the user may run: the version to execute or open, with its machine status. */
export type AgentRun = {
  kind: AgentRunKind;
  versionId: string;
  versionNumber: number;
  languageModel?: string;
  status?: string;
  jobId?: string;
  supportedPlatform?: string;
};

/**
 * An agent row on the Agents page: a Build row at its latest version, or an assigned/shared
 * version in the Assigned section, which exists only as a flow version.
 */
export type AgentRow = FlowsTableDto & {
  run?: AgentRun;
  /** False when the row has no flow record behind it, so its name cannot open the Agent Builder. */
  hasStudioLink?: boolean;
};
