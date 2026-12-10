import { useBaseLayoutStore } from "@avplatform/ui/stores";
import { CpuIcon } from "@phosphor-icons/react";

import { ROLE_TA } from "@/constants/roles";

import { HomeChatConfigureModelsLink } from "./HomeChatConfigureModelsLink";

const NOTICE_CLASS = "inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-sm text-ink-2";

/**
 * Composer notice for a workspace with no text model available. Every member
 * reaches it; only an admin role selected sees the Configure action.
 */
export const HomeChatNoModelNotice = () => {
  const isAdminRoleSelected = useBaseLayoutStore((state) => state.selectedRoles.includes(ROLE_TA));

  if (isAdminRoleSelected) {
    return <HomeChatConfigureModelsLink label="No model enabled. Configure models" />;
  }

  return (
    <span className={NOTICE_CLASS}>
      <CpuIcon className="size-3.5 shrink-0" />
      No model available. Ask an admin to enable one.
    </span>
  );
};
