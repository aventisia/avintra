import { MetaLine } from "@avplatform/ui/meta-line";
import { CaretRightIcon } from "@phosphor-icons/react";
import { Link } from "react-router-dom";

import { BrandLogoTile } from "@/components/brand-icon/BrandLogoTile";

import {
  type TelephonyProviderDefinition,
  getTelephonyProviderRoute,
  getTelephonyProviderSetup,
} from "../constants";

const STATUS_DOT_CLASS = "mr-1.5 inline-block size-1.5 rounded-full align-middle";

type ProviderStatusLabelProps = {
  provider: TelephonyProviderDefinition;
  isConfigured: boolean;
};

const ProviderStatusLabel = ({ provider, isConfigured }: ProviderStatusLabelProps) => {
  if (!getTelephonyProviderSetup(provider.slug)) {
    return (
      <span className="whitespace-nowrap text-muted-foreground">
        <span
          aria-hidden="true"
          className={`${STATUS_DOT_CLASS} border border-current bg-transparent`}
        />
        Coming soon
      </span>
    );
  }

  if (isConfigured) {
    return (
      <span className="whitespace-nowrap text-ok">
        <span aria-hidden="true" className={`${STATUS_DOT_CLASS} bg-current`} />
        Configured
      </span>
    );
  }

  return (
    <span className="whitespace-nowrap text-muted-foreground">
      <span
        aria-hidden="true"
        className={`${STATUS_DOT_CLASS} border border-current bg-transparent`}
      />
      Not set up
    </span>
  );
};

type TelephonyProviderCardProps = {
  provider: TelephonyProviderDefinition;
  isConfigured: boolean;
};

/** One provider on the Telephony page. The whole card opens the provider's page. */
export const TelephonyProviderCard = ({ provider, isConfigured }: TelephonyProviderCardProps) => {
  const isAvailable = Boolean(getTelephonyProviderSetup(provider.slug));
  const action = isAvailable ? (isConfigured ? "Configure" : "Set up") : "Coming soon";

  return (
    <article className="group relative flex flex-col rounded-md border border-line bg-surface transition-colors hover:border-line-strong">
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex items-start gap-3">
          <BrandLogoTile iconPath={provider.iconPath} />
          <div className="min-w-0 flex-1">
            <h3 className="truncate text-[14px] font-semibold leading-5 text-ink">
              <Link
                to={getTelephonyProviderRoute(provider.slug)}
                aria-label={`Open ${provider.label}`}
                className="outline-none after:absolute after:inset-0 after:rounded-md focus-visible:after:ring-2 focus-visible:after:ring-focus"
              >
                {provider.label}
              </Link>
            </h3>
            <MetaLine
              className="mt-0.5 text-[12px] text-muted-foreground"
              items={[
                <ProviderStatusLabel
                  key="status"
                  provider={provider}
                  isConfigured={isConfigured}
                />,
              ]}
            />
          </div>
        </div>
      </div>

      <div className="flex h-10 items-center gap-3 border-t border-line px-4">
        <p className="min-w-0 flex-1 truncate text-[12px] text-muted-foreground">
          {provider.description}
        </p>
        <span
          aria-hidden="true"
          className="flex shrink-0 items-center gap-0.5 text-[12px] font-medium text-muted-foreground transition-colors group-hover:text-primary-text"
        >
          {action}
          <CaretRightIcon className="size-3" />
        </span>
      </div>
    </article>
  );
};
