import { Badge } from "@avplatform/ui/badge";
import { MetaLine } from "@avplatform/ui/meta-line";

import { getBrandIconUrl } from "@/components/brand-icon/brand-icon.constant";
import { pluralize } from "@/utils/pluralize.util";

import {
  type ModelProviderDefinition,
  getProviderIconPath,
} from "../constants/model-provider-definitions";
import type { TenantModelProviderDto } from "../dtos/model-provider-dto";
import { ProviderLogo } from "./ProviderLogo";

const StateBadge = ({ config }: { config?: TenantModelProviderDto }) => {
  if (!config) return <Badge variant="outline">Not set up</Badge>;
  if (config.isDisabled) return <Badge variant="destructive">Disabled</Badge>;
  return (
    <Badge variant="outline" className="border-ok/35 text-ok">
      Enabled
    </Badge>
  );
};

type ProviderHeroProps = {
  provider: ModelProviderDefinition;
  /** The saved provider; absent until the provider is set up. */
  config?: TenantModelProviderDto;
  /** Models enabled in the page's draft; absent while the draft loads. */
  enabledCount?: number;
  /** Models the credential offers; absent while they load or without a credential. */
  availableCount?: number;
  /** True while the saved provider loads: the state badge stays hidden. */
  isLoading: boolean;
  isMuted: boolean;
};

/**
 * Provider page banner: logo, kind, name, model counts and saved state.
 */
export const ProviderHero = ({
  provider,
  config,
  enabledCount,
  availableCount,
  isLoading,
  isMuted,
}: ProviderHeroProps) => (
  <section className="relative isolate overflow-hidden rounded-lg bg-surface px-5 py-4 ring-1 ring-line">
    <img
      src={getBrandIconUrl(getProviderIconPath(provider))}
      alt=""
      className="pointer-events-none absolute -bottom-10 right-28 -z-10 size-40 rotate-[-12deg] object-contain opacity-[0.06] grayscale"
    />
    <div className="flex items-start gap-4">
      <ProviderLogo provider={provider} size="lg" isMuted={isMuted} />
      <div className="min-w-0 flex-1 pt-0.5">
        <p className="font-mono text-label uppercase text-muted-foreground">Model provider</p>
        <h2 className="truncate text-title text-ink">{provider.label}</h2>
        <MetaLine
          className="mt-2 text-[12px] text-muted-foreground"
          items={[
            enabledCount !== undefined &&
              `${enabledCount} ${pluralize(enabledCount, "model")} enabled`,
            availableCount !== undefined && `${availableCount} available`,
          ]}
        />
      </div>
      {!isLoading && (
        <div className="flex shrink-0 items-center gap-3">
          <StateBadge config={config} />
        </div>
      )}
    </div>
  </section>
);
