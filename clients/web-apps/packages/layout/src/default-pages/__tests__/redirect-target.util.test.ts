import { describe, expect, it } from "vitest";

import { getRedirectTarget } from "../redirect-target.util";

const ORIGIN = "https://app.example.com";
const REFUSED = "/accounts/login";

const target = (url: string) => getRedirectTarget(url, ORIGIN, REFUSED);

describe("getRedirectTarget", () => {
  it("follows an in-service path", () => {
    expect(target("/workspace/tenant/overview")).toBe("/workspace/tenant/overview");
  });

  it("follows a full address on the same host, reduced to its path", () => {
    expect(target("https://app.example.com/workspace/jobs?tab=1#top")).toBe(
      "/workspace/jobs?tab=1#top",
    );
  });

  it("keeps a percent-encoded query intact", () => {
    expect(target("/workspace/search?q=a%26b")).toBe("/workspace/search?q=a%26b");
  });

  it("refuses another host", () => {
    expect(target("https://example.org")).toBe(REFUSED);
    expect(target("https://app.example.com.evil.example/x")).toBe(REFUSED);
    expect(target("https://app.example.com:8443/x")).toBe(REFUSED);
  });

  it("refuses script, data and protocol-relative addresses", () => {
    expect(target("javascript:alert(1)")).toBe(REFUSED);
    expect(target("JaVaScRiPt:alert(1)")).toBe(REFUSED);
    expect(target("data:text/html,<script>alert(1)</script>")).toBe(REFUSED);
    expect(target("//example.org")).toBe(REFUSED);
    expect(target("/\\example.org")).toBe(REFUSED);
    expect(target("https:example.org")).toBe(REFUSED);
  });

  it("refuses an address whose username points the reader at another host", () => {
    expect(target("https://app.example.com@example.org/x")).toBe(REFUSED);
  });

  it("refuses a blob address even on the same host", () => {
    expect(target("blob:https://app.example.com/x")).toBe(REFUSED);
  });

  it("refuses an address with credentials, even on the same host", () => {
    expect(target("https://u:p@app.example.com/x")).toBe(REFUSED);
  });

  it("refuses paths that dot segments collapse into another host", () => {
    expect(target("/.//example.org")).toBe(REFUSED);
    expect(target("/..//example.org")).toBe(REFUSED);
    expect(target("/a/..//example.org")).toBe(REFUSED);
    expect(target("/%2e//example.org")).toBe(REFUSED);
    expect(target("/.\\/example.org")).toBe(REFUSED);
    expect(target("/./\\example.org")).toBe(REFUSED);
    expect(target("https://app.example.com/.//example.org")).toBe(REFUSED);
    expect(target("https://app.example.com//example.org")).toBe(REFUSED);
    expect(target("https://app.example.com/\\example.org")).toBe(REFUSED);
    expect(target("https://app.example.com/\\/example.org")).toBe(REFUSED);
  });

  it("refuses malformed addresses and control characters", () => {
    expect(target("http://")).toBe(REFUSED);
    expect(target("/\u0000evil")).toBe(REFUSED);
    expect(target("%")).toBe(REFUSED);
  });
});
