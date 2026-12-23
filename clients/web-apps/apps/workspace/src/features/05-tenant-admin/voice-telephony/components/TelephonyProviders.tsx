import { EmptyState, Skeleton } from "@avplatform/ui";
import { RecordSection } from "@avplatform/ui/record-sheet";
import { TableCNHeading } from "@avplatform/ui/table-cn";
import { MagnifyingGlassIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useMemo, useState } from "react";

import { ProviderSearchInput } from "@/components/provider-search-input/ProviderSearchInput";

import { telephonyProviderDefinitions } from "../constants";
import { useFetchTenantTelephonySetting } from "../hooks/useFetchTenantTelephonySetting.hook";
import { TelephonyProviderCard } from "./TelephonyProviderCard";

const GRID_CLASS = "grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4";

const ProviderGridSkeleton = () => (
  <div className={GRID_CLASS}>
    {Array.from({ length: 4 }, (_, index) => (
      <Skeleton key={index} className="h-[132px] rounded-md" />
    ))}
  </div>
);

/**
 * Tenant Admin > Telephony: card options for each telephony provider; Twilio is configurable now
 * and the others are marked as coming soon.
 */
export const TelephonyProviders = () => {
  const { setting, isLoading, isError } = useFetchTenantTelephonySetting();
  const [search, setSearch] = useState("");
  const isTwilioConfigured = Boolean(setting?.twilioCredentialName);

  const filteredProviders = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return telephonyProviderDefinitions;
    return telephonyProviderDefinitions.filter((provider) =>
      provider.label.toLowerCase().includes(query),
    );
  }, [search]);

  const renderContent = () => {
    if (isLoading) return <ProviderGridSkeleton />;
    if (isError) {
      return (
        <EmptyState
          Icon={WarningCircleIcon}
          primaryMessage="Couldn't load telephony settings"
          secondaryMessage="Refresh the page to try again."
          className="h-52"
        />
      );
    }
    if (filteredProviders.length === 0) {
      return (
        <EmptyState
          Icon={MagnifyingGlassIcon}
          primaryMessage="No providers found"
          secondaryMessage="Try a different provider name."
          className="h-52"
        />
      );
    }

    return (
      <RecordSection title="Providers" count={filteredProviders.length}>
        <div className={GRID_CLASS}>
          {filteredProviders.map((provider) => (
            <TelephonyProviderCard
              key={provider.slug}
              provider={provider}
              isConfigured={provider.slug === "twilio" && isTwilioConfigured}
            />
          ))}
        </div>
      </RecordSection>
    );
  };

  return (
    <>
      <div className="space-y-4">
        <div className="min-w-0">
          <TableCNHeading heading="Telephony" />
          <p className="mt-[5px] text-[13px] text-muted-foreground">
            Connect telephony providers to power phone calls, numbers, and websites for your agents.
          </p>
        </div>
        <ProviderSearchInput
          value={search}
          onChange={setSearch}
          label="Search providers"
          placeholder="Search providers..."
        />
      </div>
      {renderContent()}
    </>
  );
};
