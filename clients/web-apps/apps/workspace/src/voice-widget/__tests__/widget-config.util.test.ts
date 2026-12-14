import { describe, expect, it } from "vitest";

import { parseWidgetBootstrap } from "../widget-config.util";

const hash = (params: Record<string, string>): string =>
  `#${new URLSearchParams(params).toString()}`;

describe("parseWidgetBootstrap", () => {
  it("reads the embed config and normalizes the host origin", () => {
    const bootstrap = parseWidgetBootstrap(
      hash({
        apiKey: " av-widget-key ",
        tenantId: " tenant-1 ",
        origin: "https://Shop.Example.com/checkout",
        title: "Shopping assistant",
        variables: JSON.stringify({ plan: "pro", seats: 3 }),
      }),
    );

    expect(bootstrap.issue).toBeNull();
    expect(bootstrap.config).toEqual({
      apiKey: "av-widget-key",
      tenantId: "tenant-1",
      hostOrigin: "https://shop.example.com",
      title: "Shopping assistant",
      variables: { plan: "pro" },
    });
  });

  it("uses the default title and no variables when they are missing", () => {
    const bootstrap = parseWidgetBootstrap(
      hash({
        apiKey: "av-widget-key",
        tenantId: "tenant-1",
        origin: "https://shop.example.com",
      }),
    );

    expect(bootstrap.config?.title).toBe("Voice assistant");
    expect(bootstrap.config?.variables).toEqual({});
  });

  it("reports missing key, tenant, or origin instead of starting a call", () => {
    expect(parseWidgetBootstrap(hash({ tenantId: "tenant-1" })).config).toBeNull();
    expect(
      parseWidgetBootstrap(hash({ apiKey: "av-key", origin: "https://a.example" })).issue,
    ).toContain("missing");
  });

  it("rejects an origin that is not an http origin", () => {
    const bootstrap = parseWidgetBootstrap(
      hash({
        apiKey: "av-widget-key",
        tenantId: "tenant-1",
        origin: "javascript:alert(1)",
      }),
    );

    expect(bootstrap.config).toBeNull();
  });

  it("drops malformed variable JSON and non-string values", () => {
    expect(
      parseWidgetBootstrap(
        hash({
          apiKey: "av-widget-key",
          tenantId: "tenant-1",
          origin: "https://shop.example.com",
          variables: "{not-json",
        }),
      ).config?.variables,
    ).toEqual({});

    expect(
      parseWidgetBootstrap(
        hash({
          apiKey: "av-widget-key",
          tenantId: "tenant-1",
          origin: "https://shop.example.com",
          variables: JSON.stringify(["a"]),
        }),
      ).config?.variables,
    ).toEqual({});
  });
});
