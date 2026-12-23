import type { ReactNode } from "react";

import { BrandLogoTile } from "@/components/brand-icon/BrandLogoTile";
import { getBrandIconUrl } from "@/components/brand-icon/brand-icon.constant";

import type { TelephonyProviderDefinition } from "../constants";

type TelephonyProviderHeroProps = {
  provider: TelephonyProviderDefinition;
  badge?: ReactNode;
};

/**
 * Provider page banner: logo, kind, name, description and state badge.
 */
export const TelephonyProviderHero = ({ provider, badge }: TelephonyProviderHeroProps) => (
  <section className="relative isolate overflow-hidden rounded-lg bg-surface px-5 py-4 ring-1 ring-line">
    <img
      src={getBrandIconUrl(provider.iconPath)}
      alt=""
      className="pointer-events-none absolute -bottom-10 right-28 -z-10 size-40 rotate-[-12deg] object-contain opacity-[0.06] grayscale"
    />
    <div className="flex items-start gap-4">
      <BrandLogoTile iconPath={provider.iconPath} size="lg" />
      <div className="min-w-0 flex-1 pt-0.5">
        <p className="font-mono text-label uppercase text-muted-foreground">Telephony provider</p>
        <h2 className="truncate text-title text-ink">{provider.label}</h2>
        <p className="mt-2 text-[12px] text-muted-foreground">{provider.description}</p>
      </div>
      {badge && <div className="flex shrink-0 items-center gap-3">{badge}</div>}
    </div>
  </section>
);
