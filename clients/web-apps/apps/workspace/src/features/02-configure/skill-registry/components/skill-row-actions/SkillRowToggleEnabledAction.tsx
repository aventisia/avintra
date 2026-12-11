import { SimpleDDMenuItem } from "@avplatform/ui/dropdown-menu";

import { useToggleLibrarySkill } from "../../hooks/useToggleLibrarySkill.hook";

type SkillRowToggleEnabledActionProps = {
  skillId: string;
  isEnabled?: boolean;
};

export const SkillRowToggleEnabledAction = ({
  skillId,
  isEnabled = false,
}: SkillRowToggleEnabledActionProps) => {
  const { canToggle, isPending, toggle } = useToggleLibrarySkill();

  if (!canToggle) {
    return null;
  }

  return (
    <SimpleDDMenuItem
      disabled={isPending}
      onClick={() => toggle({ id: skillId, isEnabled: !isEnabled })}
    >
      {isEnabled ? "Disable for tenant" : "Enable for tenant"}
    </SimpleDDMenuItem>
  );
};
