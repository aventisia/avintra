import { FlowTypesEnum } from "@avplatform/ui/enums";

import type { FlowsTableDto } from "@/features/flows-popover/dtos/flows-table-dto";

export type ManagerAgentOption = {
  id: string;
  name: string;
};

/** Published Voice agents, other than the current one, sorted for the manager picker. */
export const getManagerAgentOptions = (
  flows: FlowsTableDto[] | undefined,
  currentFlowId: string,
): ManagerAgentOption[] =>
  (flows ?? [])
    .filter((flow): flow is FlowsTableDto & { id: string } =>
      Boolean(
        flow.id &&
        flow.id !== currentFlowId &&
        flow.type === FlowTypesEnum.VoiceAgent &&
        flow.isPublished === true &&
        !flow.isArchived,
      ),
    )
    .sort((first, second) => first.name.localeCompare(second.name))
    .map(({ id, name }) => ({ id, name }));

/** Stored manager id that no longer resolves to a pickable option, if any. */
export const getStaleManagerId = (
  options: ManagerAgentOption[],
  value: string | undefined,
  noManagerValue: string,
): string | null =>
  value && value !== noManagerValue && !options.some((option) => option.id === value)
    ? value
    : null;
