import { Badge } from "@avplatform/ui/badge";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@avplatform/ui/breadcrumb";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import { NavLink, Navigate, useParams } from "react-router-dom";

import {
  TELEPHONY_ROUTE,
  type TelephonyProviderDefinition,
  findTelephonyProviderDefinition,
  getTelephonyProviderSetup,
} from "../constants";
import { useFetchTenantTelephonySetting } from "../hooks/useFetchTenantTelephonySetting.hook";
import { PhoneNumbersSection } from "./PhoneNumbersSection";
import { TelephonyProviderComingSoon } from "./TelephonyProviderComingSoon";
import { TelephonyProviderHero } from "./TelephonyProviderHero";
import { TelephonySettingsSection } from "./TelephonySettingsSection";

const TwilioStateBadge = () => {
  const { setting, isLoading, isError } = useFetchTenantTelephonySetting();
  if (isLoading || isError) return null;
  if (!setting?.twilioCredentialName) return <Badge variant="outline">Not set up</Badge>;

  return (
    <Badge variant="outline" className="border-ok/35 text-ok">
      Configured
    </Badge>
  );
};

const TelephonyProviderEditor = ({ provider }: { provider: TelephonyProviderDefinition }) => {
  useDocumentTitle(`${provider.label} - Telephony`);
  const setup = getTelephonyProviderSetup(provider.slug);

  return (
    <div className="space-y-4 pb-4 pt-[17px]">
      <h2 className="ml-1 flex w-full items-center truncate text-lg font-medium text-ink">
        <Breadcrumb>
          <BreadcrumbList>
            <BreadcrumbItem>
              <BreadcrumbLink asChild>
                <NavLink to={TELEPHONY_ROUTE}>Telephony</NavLink>
              </BreadcrumbLink>
            </BreadcrumbItem>
            <BreadcrumbSeparator />
            <BreadcrumbItem>
              <BreadcrumbPage className="max-w-64 truncate">{provider.label}</BreadcrumbPage>
            </BreadcrumbItem>
          </BreadcrumbList>
        </Breadcrumb>
      </h2>

      <TelephonyProviderHero
        provider={provider}
        badge={
          setup === "twilio" ? <TwilioStateBadge /> : <Badge variant="outline">Coming soon</Badge>
        }
      />

      {setup === "twilio" ? (
        <div className="space-y-4">
          <TelephonySettingsSection />
          <PhoneNumbersSection />
        </div>
      ) : (
        <TelephonyProviderComingSoon provider={provider} />
      )}
    </div>
  );
};

/**
 * One telephony provider's page: Twilio keeps the existing tenant configuration, while providers
 * that are not available yet show a coming soon state. An unknown provider returns to the cards.
 */
export const TelephonyProviderPage = () => {
  const { provider: segment } = useParams();
  const provider = findTelephonyProviderDefinition(segment);

  if (!provider) return <Navigate to={TELEPHONY_ROUTE} replace />;

  return <TelephonyProviderEditor key={provider.slug} provider={provider} />;
};
