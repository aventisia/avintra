import { SimpleDDMenuItem } from "@avplatform/ui/dropdown-menu";
import { useShowAlertHandler } from "@avplatform/ui/hooks";

import { useToggleGlobalSkill } from "../../hooks/useToggleGlobalSkill.hook";

type SkillRowToggleGlobalActionProps = {
  skillId: string;
  skillName?: string;
  isEnabled?: boolean;
};

export const SkillRowToggleGlobalAction = ({
  skillId,
  skillName,
  isEnabled = false,
}: SkillRowToggleGlobalActionProps) => {
  const { canToggle, isPending, toggle } = useToggleGlobalSkill();
  const { showCustomAlertDialog } = useShowAlertHandler();

  if (!canToggle) {
    return null;
  }

  // Disabling here switches the skill off platform-wide for every tenant, so
  // confirm explicitly; enabling back on needs no confirmation.
  const handleToggle = () => {
    if (isEnabled) {
      showCustomAlertDialog({
        confirmActionFn: () => toggle({ id: skillId, isEnabled: false }),
        confirmBtnText: "Yes, disable globally",
        title: "Disable global skill?",
        description: `Are you sure you want to disable "${skillName ?? skillId}" for every tenant? Agents in all tenants stop seeing it until it is enabled again.`,
      });
      return;
    }
    toggle({ id: skillId, isEnabled: true });
  };

  return (
    <SimpleDDMenuItem disabled={isPending} onClick={handleToggle}>
      {isEnabled ? "Disable globally" : "Enable globally"}
    </SimpleDDMenuItem>
  );
};
