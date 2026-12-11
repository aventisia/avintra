import { SimpleDDMenuItem } from "@avplatform/ui/dropdown-menu";

import { useToggleGlobalSkill } from "../../hooks/useToggleGlobalSkill.hook";

type SkillRowToggleGlobalActionProps = {
  skillId: string;
  isEnabled?: boolean;
};

export const SkillRowToggleGlobalAction = ({
  skillId,
  isEnabled = false,
}: SkillRowToggleGlobalActionProps) => {
  const { canToggle, isPending, toggle } = useToggleGlobalSkill();

  if (!canToggle) {
    return null;
  }

  return (
    <SimpleDDMenuItem
      disabled={isPending}
      onClick={() => toggle({ id: skillId, isEnabled: !isEnabled })}
    >
      {isEnabled ? "Disable" : "Enable"}
    </SimpleDDMenuItem>
  );
};
