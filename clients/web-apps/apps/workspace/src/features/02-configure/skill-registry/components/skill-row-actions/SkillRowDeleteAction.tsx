import { DeleteDDMenuItem } from "@avplatform/ui/dropdown-menu";
import { useListOptimisticMutation, useShowAlertHandler } from "@avplatform/ui/hooks";

import { getAssignedFlows } from "@/features/resource-flow-access/apis/resource-flow-access.apis";
import { ResourceTypeEnum } from "@/features/resource-user-access/enums/resource-type-enum";

import { skillOptimisticMutationFn } from "../../apis/skill-registry.apis";
import { SkillTableDto } from "../../dtos/skill-table.dto";
import { useTableTab } from "../../hooks/useTableTab.hook";

interface SkillRowDeleteActionProps {
  rowId: string;
}

export const SkillRowDeleteAction = ({ rowId }: SkillRowDeleteActionProps) => {
  // Get showAlert handler
  const { showCustomAlertDialog } = useShowAlertHandler();

  // Use this in place DATA_QUERY_KEY to handle Personal/Shared tabs list
  const { queryKey } = useTableTab();

  // Get mutation function to delete the skill
  const { mutate: deleteSkill } = useListOptimisticMutation<
    string,
    SkillTableDto | boolean,
    SkillTableDto
  >([rowId], skillOptimisticMutationFn, queryKey);

  // Return Delete alert dialog trigger
  return (
    <DeleteDDMenuItem
      onClick={() => {
        void (async () => {
          let usageNote = "This may affect any agent that uses it.";
          try {
            const assigned = await getAssignedFlows(ResourceTypeEnum.Skill, rowId);
            const flows = assigned?.data ?? [];
            if (flows.length > 0) {
              const names = flows
                .slice(0, 3)
                .map((flow) => flow.name)
                .join(", ");
              const more = flows.length > 3 ? ` and ${flows.length - 3} more` : "";
              usageNote = `It is currently used in ${flows.length} flow${flows.length === 1 ? "" : "s"} (${names}${more}); deleting removes it from those flows.`;
            }
          } catch {
            // Fall back to the generic warning when usage cannot be loaded.
          }
          showCustomAlertDialog({
            confirmActionFn: () =>
              deleteSkill({
                payload: rowId,
                crudAction: "delete",
              }),
            confirmBtnText: "Yes, delete",
            title: "Delete skill?",
            description: `Are you sure you want to delete this skill? ${usageNote}`,
          });
        })();
      }}
    />
  );
};
