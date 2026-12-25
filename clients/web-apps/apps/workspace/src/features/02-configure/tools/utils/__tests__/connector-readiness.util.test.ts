import { describe, expect, it } from "vitest";

import { ToolAuthenticationTypeEnum } from "../../enums/tool-authentication-type-enum";
import {
  connectorConnectionIssue,
  connectorNeedsCredential,
  isConnectorReady,
  isKeyAuthMethod,
  isKeyConnector,
} from "../connector-readiness.util";

const base = { isAdded: true, connectionState: "NotConnected" as const };

describe("connector readiness", () => {
  it("needs a credential for an API-key or OAuth connector", () => {
    const connector = {
      authenticationType: ToolAuthenticationTypeEnum.Bearer,
      credentialType: "GitHub",
    };
    expect(connectorNeedsCredential(connector)).toBe(true);
    expect(isConnectorReady({ ...connector, ...base })).toBe(false);
    expect(isConnectorReady({ ...connector, ...base, connectionState: "Connected" })).toBe(true);
    expect(isConnectorReady({ ...connector, ...base, credentialId: "credential-1" })).toBe(false);
  });

  it("treats a no-auth custom tool as ready without a credential", () => {
    const connector = { authenticationType: ToolAuthenticationTypeEnum.None, credentialType: null };
    expect(connectorNeedsCredential(connector)).toBe(false);
    expect(isConnectorReady({ ...connector, ...base, connectionState: "Connected" })).toBe(true);
  });

  it("is not ready until the connector is added", () => {
    const connector = { authenticationType: ToolAuthenticationTypeEnum.None, credentialType: null };
    expect(isConnectorReady({ ...connector, isAdded: false, connectionState: "Connected" })).toBe(
      false,
    );
  });

  it("identifies connected key credentials for replace and remove actions", () => {
    expect(isKeyAuthMethod("api_key")).toBe(true);
    expect(isKeyAuthMethod("bot_token")).toBe(true);
    expect(isKeyAuthMethod("oauth_2")).toBe(false);
    expect(isKeyConnector({ authMethod: "api_key", connectionState: "Connected" })).toBe(true);
    expect(isKeyConnector({ authMethod: "api_key", connectionState: "NotConnected" })).toBe(false);
    expect(isKeyConnector({ authMethod: "oauth_2", connectionState: "Connected" })).toBe(false);
  });

  it("surfaces cleanup pending and non-connected states", () => {
    expect(connectorConnectionIssue({ state: "Connected" })).toBeNull();
    expect(
      connectorConnectionIssue({ state: "ReconnectNeeded", errorCode: "cleanup_pending" }),
    ).toContain("cleanup is still pending");
    expect(
      connectorConnectionIssue({ state: "NotConnected", errorCode: "sidecar_unavailable" }),
    ).toBe("sidecar unavailable");
    expect(connectorConnectionIssue({ state: "Pending" })).toContain("did not reach");
  });
});
