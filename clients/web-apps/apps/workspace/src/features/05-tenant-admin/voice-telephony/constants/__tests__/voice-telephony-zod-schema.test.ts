import { describe, expect, it, vi } from "vitest";

// IMPORTANT NOTE: the schema imports @avplatform/ui/utils, whose barrel reads `window`
// at load time, so the stub must exist before the dynamic import runs.
vi.stubGlobal("window", {});

const { phoneNumberZodSchema, telephonySettingZodSchema } =
  await import("../voice-telephony-zod-schema.constant");

describe("telephonySettingZodSchema", () => {
  it("accepts an E.164 caller ID, SIP domain, and from number", () => {
    const result = telephonySettingZodSchema.safeParse({
      twilioCredentialName: "MY_Twillio",
      callerIdNumber: "+14155550123",
      sipDomain: "example.pstn.twilio.com",
      sipFromNumber: "+14155550124",
    });

    expect(result.success).toBe(true);
  });

  it("accepts empty optional values", () => {
    const result = telephonySettingZodSchema.safeParse({
      twilioCredentialName: "MY_Twillio",
      callerIdNumber: "",
      sipDomain: "",
      sipFromNumber: "",
    });

    expect(result.success).toBe(true);
  });

  it("rejects a caller ID that is not E.164", () => {
    const result = telephonySettingZodSchema.safeParse({
      twilioCredentialName: "MY_Twillio",
      callerIdNumber: "415-555-0123",
      sipDomain: "",
      sipFromNumber: "",
    });

    expect(result.success).toBe(false);
  });

  it("rejects a SIP domain that is not a hostname", () => {
    const result = telephonySettingZodSchema.safeParse({
      twilioCredentialName: "MY_Twillio",
      callerIdNumber: "",
      sipDomain: "not a domain",
      sipFromNumber: "",
    });

    expect(result.success).toBe(false);
  });

  it("rejects a missing credential name", () => {
    const result = telephonySettingZodSchema.safeParse({
      twilioCredentialName: "",
      callerIdNumber: "",
      sipDomain: "",
      sipFromNumber: "",
    });

    expect(result.success).toBe(false);
  });

  it("rejects a whitespace-only credential name", () => {
    const result = telephonySettingZodSchema.safeParse({
      twilioCredentialName: "   ",
      callerIdNumber: "",
      sipDomain: "",
      sipFromNumber: "",
    });

    expect(result.success).toBe(false);
  });
});

describe("phoneNumberZodSchema", () => {
  const agentMode = {
    phoneNumber: "+14155550123",
    routingMode: "agent" as const,
    flowId: "11111111-1111-1111-1111-111111111111",
    welcomeMessage: "",
    menuOptions: [],
  };

  const menuOption = (flowId: string) => ({ flowId });

  it("accepts one E.164 number mapped to an agent", () => {
    const result = phoneNumberZodSchema.safeParse(agentMode);

    expect(result.success).toBe(true);
  });

  it("accepts a two-option menu", () => {
    const result = phoneNumberZodSchema.safeParse({
      phoneNumber: "+14155550123",
      routingMode: "menu",
      flowId: "",
      welcomeMessage: "Welcome to support.",
      menuOptions: [menuOption(agentMode.flowId), menuOption(agentMode.flowId)],
    });

    expect(result.success).toBe(true);
  });

  it("rejects agent mode without an agent", () => {
    expect(phoneNumberZodSchema.safeParse({ ...agentMode, flowId: "" }).success).toBe(false);
  });

  it("rejects a number without a country code", () => {
    expect(
      phoneNumberZodSchema.safeParse({ ...agentMode, phoneNumber: "4155550123" }).success,
    ).toBe(false);
  });

  it("rejects menu mode with fewer than two options", () => {
    expect(
      phoneNumberZodSchema.safeParse({
        phoneNumber: "+14155550123",
        routingMode: "menu",
        flowId: "",
        welcomeMessage: "",
        menuOptions: [menuOption(agentMode.flowId)],
      }).success,
    ).toBe(false);
  });

  it("rejects a menu row without an agent", () => {
    expect(
      phoneNumberZodSchema.safeParse({
        phoneNumber: "+14155550123",
        routingMode: "menu",
        flowId: "",
        welcomeMessage: "",
        menuOptions: [menuOption(agentMode.flowId), menuOption("")],
      }).success,
    ).toBe(false);
  });

  it("rejects more than nine options", () => {
    expect(
      phoneNumberZodSchema.safeParse({
        phoneNumber: "+14155550123",
        routingMode: "menu",
        flowId: "",
        welcomeMessage: "",
        menuOptions: Array.from({ length: 10 }, () => menuOption(agentMode.flowId)),
      }).success,
    ).toBe(false);
  });

  it("rejects a welcome message longer than 500 characters", () => {
    expect(
      phoneNumberZodSchema.safeParse({
        phoneNumber: "+14155550123",
        routingMode: "menu",
        flowId: "",
        welcomeMessage: "a".repeat(501),
        menuOptions: [menuOption(agentMode.flowId), menuOption(agentMode.flowId)],
      }).success,
    ).toBe(false);
  });

  it("accepts a 500-character welcome message in menu mode", () => {
    expect(
      phoneNumberZodSchema.safeParse({
        phoneNumber: "+14155550123",
        routingMode: "menu",
        flowId: "",
        welcomeMessage: "a".repeat(500),
        menuOptions: [menuOption(agentMode.flowId), menuOption(agentMode.flowId)],
      }).success,
    ).toBe(true);
  });

  it("accepts an overlong hidden welcome message in agent mode", () => {
    expect(
      phoneNumberZodSchema.safeParse({
        ...agentMode,
        welcomeMessage: "a".repeat(501),
      }).success,
    ).toBe(true);
  });
});
