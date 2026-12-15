import { describe, expect, it } from "vitest";

import { ToolAuthenticationTypeEnum } from "../../enums/tool-authentication-type-enum";
import { connectorNeedsCredential, isConnectorReady } from "../connector-readiness.util";

const base = { isAdded: true, credentialId: null };

describe("connector readiness", () => {
  it("needs a credential for an API-key or OAuth connector", () => {
    const connector = {
      authenticationType: ToolAuthenticationTypeEnum.Bearer,
      credentialType: "GitHub",
    };
    expect(connectorNeedsCredential(connector)).toBe(true);
    expect(isConnectorReady({ ...connector, ...base })).toBe(false);
    expect(isConnectorReady({ ...connector, ...base, credentialId: "credential-1" })).toBe(true);
  });

  it("treats a no-auth custom tool as ready without a credential", () => {
    const connector = { authenticationType: ToolAuthenticationTypeEnum.None, credentialType: null };
    expect(connectorNeedsCredential(connector)).toBe(false);
    expect(isConnectorReady({ ...connector, ...base })).toBe(true);
  });

  it("is not ready until the connector is added", () => {
    const connector = { authenticationType: ToolAuthenticationTypeEnum.None, credentialType: null };
    expect(isConnectorReady({ ...connector, isAdded: false, credentialId: null })).toBe(false);
  });
});
