export { TELEPHONY_ROUTE, getTelephonyProviderRoute } from "./telephony-route.constant";
export {
  findTelephonyProviderDefinition,
  getTelephonyProviderSetup,
  telephonyProviderDefinitions,
  type TelephonyProviderDefinition,
  type TelephonyProviderSetupId,
  type TelephonyProviderSlug,
} from "./telephony-provider-definitions.constant";

/**
 * Unique key for the tenant telephony setting query client entry.
 */
export const TENANT_TELEPHONY_SETTING_QUERY_KEY = ["tenantTelephonySetting"];

/**
 * Unique key for the telephony phone numbers query client entry.
 */
export const TELEPHONY_PHONE_NUMBERS_QUERY_KEY = ["telephonyPhoneNumbers"];
