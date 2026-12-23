import { describe, expect, it } from "vitest";

import {
  findTelephonyProviderDefinition,
  getTelephonyProviderSetup,
  telephonyProviderDefinitions,
} from "../telephony-provider-definitions.constant";
import { getTelephonyProviderRoute } from "../telephony-route.constant";

describe("telephony providers", () => {
  it("lists the providers in display order", () => {
    expect(
      ["twilio", "telnyx", "plivo", "exotel"].map(
        (slug) => findTelephonyProviderDefinition(slug)?.label,
      ),
    ).toEqual(["Twilio", "Telnyx", "Plivo", "Exotel"]);
  });

  it("finds a provider ignoring case and returns undefined for unknown slugs", () => {
    expect(findTelephonyProviderDefinition("TwIlIo")?.slug).toBe("twilio");
    expect(findTelephonyProviderDefinition("unknown")).toBeUndefined();
    expect(findTelephonyProviderDefinition()).toBeUndefined();
  });

  it("has a setup page only for Twilio", () => {
    expect(
      telephonyProviderDefinitions
        .filter((provider) => getTelephonyProviderSetup(provider.slug))
        .map((provider) => provider.slug),
    ).toEqual(["twilio"]);
    expect(getTelephonyProviderSetup("telnyx")).toBeUndefined();
  });

  it("builds the provider page route", () => {
    expect(getTelephonyProviderRoute("twilio")).toBe("/tenant/telephony/twilio");
  });
});
