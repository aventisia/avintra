import { describe, expect, it } from "vitest";

import { parseWidgetBootstrap } from "../widget-config.util";

const hash = (params: Record<string, string>): string =>
  `#${new URLSearchParams(params).toString()}`;

describe("parseWidgetBootstrap", () => {
  it("reads the embed config and normalizes the host origin", () => {
    const bootstrap = parseWidgetBootstrap(
      hash({
        origin: "https://Shop.Example.com/checkout",
        title: "Shopping assistant",
      }),
    );

    expect(bootstrap.issue).toBeNull();
    expect(bootstrap.config).toEqual({
      hostOrigin: "https://shop.example.com",
      title: "Shopping assistant",
    });
  });

  it("uses the default title when it is missing", () => {
    const bootstrap = parseWidgetBootstrap(
      hash({
        origin: "https://shop.example.com",
      }),
    );

    expect(bootstrap.config?.title).toBe("Voice assistant");
  });

  it("reports a missing host origin instead of starting a call", () => {
    const bootstrap = parseWidgetBootstrap(hash({ title: "Voice assistant" }));

    expect(bootstrap.config).toBeNull();
    expect(bootstrap.issue).toContain("missing");
  });

  it("rejects outdated hashes that still carry a browser API key or tenant", () => {
    expect(
      parseWidgetBootstrap(
        hash({
          apiKey: "av-key",
          tenantId: "tenant-1",
          origin: "https://shop.example.com",
        }),
      ).issue,
    ).toContain("outdated");
  });

  it("rejects an origin that is not an http origin", () => {
    const bootstrap = parseWidgetBootstrap(
      hash({
        origin: "javascript:alert(1)",
      }),
    );

    expect(bootstrap.config).toBeNull();
  });
});
