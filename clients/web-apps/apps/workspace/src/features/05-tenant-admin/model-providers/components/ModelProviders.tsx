import { EmptyState, Skeleton } from "@avplatform/ui";
import { RecordSection } from "@avplatform/ui/record-sheet";
import { TableCNHeading } from "@avplatform/ui/table-cn";
import { MagnifyingGlassIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { type ReactNode, useMemo, useState } from "react";

import { ProviderSearchInput } from "@/components/provider-search-input/ProviderSearchInput";

import { modelProviderDefinitions } from "../constants/model-provider-definitions";
import { useFetchModelProviders } from "../hooks/useFetchModelProviders";
import { type ProviderCardEntry, groupProviderCards } from "../utils/provider-cards.util";
import { ProviderCard } from "./ProviderCard";

const GRID_CLASS = "grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4";

const ProviderGrid = ({ entries }: { entries: ProviderCardEntry[] }) => (
  <div className={GRID_CLASS}>
    {entries.map((entry) => (
      <ProviderCard key={entry.provider.value} {...entry} />
    ))}
  </div>
);

const ProviderGridSkeleton = () => (
  <div className={GRID_CLASS}>
    {Array.from({ length: 6 }, (_, index) => (
      <Skeleton key={index} className="h-[150px] rounded-md" />
    ))}
  </div>
);

/**
 * Tenant Admin > Models: the providers the tenant has configured, then the popular providers and
 * all the others still to set up. Cards keep their place when a provider is turned on or off.
 */
export const ModelProviders = () => {
  const { data, isLoading, isError } = useFetchModelProviders();
  const [search, setSearch] = useState("");

  const { configured, popular, other } = useMemo(
    () =>
      groupProviderCards({
        definitions: modelProviderDefinitions,
        configs: data?.data ?? [],
        search,
      }),
    [data, search],
  );

  const renderContent = (): ReactNode => {
    if (isLoading) return <ProviderGridSkeleton />;
    if (isError) {
      return (
        <EmptyState
          Icon={WarningCircleIcon}
          primaryMessage="Couldn't load model providers"
          secondaryMessage="Refresh the page to try again."
          className="h-52"
        />
      );
    }
    if (configured.length + popular.length + other.length === 0) {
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
      <>
        {configured.length > 0 && (
          <RecordSection title="Configured providers" count={configured.length}>
            <ProviderGrid entries={configured} />
          </RecordSection>
        )}
        {popular.length > 0 && (
          <RecordSection title="Popular providers" count={popular.length}>
            <ProviderGrid entries={popular} />
          </RecordSection>
        )}
        {other.length > 0 && (
          <RecordSection title="Other providers" count={other.length}>
            <ProviderGrid entries={other} />
          </RecordSection>
        )}
      </>
    );
  };

  return (
    <div className="space-y-6 pb-6 pt-[17px]">
      <div className="space-y-4">
        <div className="min-w-0">
          <TableCNHeading heading="Models" />
          <p className="mt-[5px] text-[13px] text-muted-foreground">
            Connect AI model providers and choose which of their models your tenant can use.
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
    </div>
  );
};
