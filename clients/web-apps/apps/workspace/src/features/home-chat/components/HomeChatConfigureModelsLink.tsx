import { CpuIcon } from "@phosphor-icons/react";
import { Link } from "react-router-dom";

import { MODEL_PROVIDERS_ROUTE } from "@/features/05-tenant-admin/model-providers";

const LINK_CLASS =
  "inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-sm text-ink-2 transition-colors hover:bg-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus";

/** Opens Model Providers from the composer or the model picker's footer. */
export const HomeChatConfigureModelsLink = ({ label = "Configure models" }: { label?: string }) => (
  <Link to={MODEL_PROVIDERS_ROUTE} className={LINK_CLASS}>
    <CpuIcon className="size-3.5 shrink-0" />
    {label}
  </Link>
);
