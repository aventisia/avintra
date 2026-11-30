import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const location = { pathname: "/accounts/desktop/callback", search: "", hash: "" };
const replaceState = vi.fn();

type CallbackUtil = typeof import("../desktop-callback.util");
let callbackUtil: CallbackUtil;

const VERIFIER = "v".repeat(43);
const validFragment = `#code=abc_DEF&state=${"s".repeat(20)}&verifier=${VERIFIER}`;

beforeEach(async () => {
  vi.resetModules();
  replaceState.mockClear();
  location.pathname = "/accounts/desktop/callback";
  location.search = "";
  location.hash = "";

  vi.stubGlobal("window", { location, history: { replaceState } });

  callbackUtil = await import("../desktop-callback.util");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("captureDesktopCallbackFragment", () => {
  it("captures a valid fragment and clears it from the address bar", () => {
    location.hash = validFragment;

    callbackUtil.captureDesktopCallbackFragment();

    expect(callbackUtil.getDesktopCallbackValues()).toEqual({
      code: "abc_DEF",
      state: "s".repeat(20),
      verifier: VERIFIER,
    });
    expect(replaceState).toHaveBeenCalledWith(null, "", "/accounts/desktop/callback");
  });

  it("rejects a tampered fragment", () => {
    location.hash = "#code=abc DEF&state=short&verifier=missing";

    callbackUtil.captureDesktopCallbackFragment();

    expect(callbackUtil.getDesktopCallbackValues()).toBeNull();
    expect(replaceState).toHaveBeenCalled();
  });

  it("returns no values when the fragment is missing", () => {
    callbackUtil.captureDesktopCallbackFragment();

    expect(callbackUtil.getDesktopCallbackValues()).toBeNull();
  });

  it("ignores other pages and their query string", () => {
    location.pathname = "/accounts/login";
    location.search = "?state=one";

    callbackUtil.captureDesktopCallbackFragment();

    expect(callbackUtil.getDesktopCallbackValues()).toBeNull();
    expect(replaceState).not.toHaveBeenCalled();
  });
});

describe("getExchangeErrorMessage", () => {
  it("keeps the backend message from a plain-text failure", () => {
    expect(
      callbackUtil.getExchangeErrorMessage({
        response: { data: "Invalid or expired desktop sign-in code." },
      }),
    ).toBe("Invalid or expired desktop sign-in code.");
  });

  it("keeps a string rejection", () => {
    expect(callbackUtil.getExchangeErrorMessage("Sign-in was refused.")).toBe(
      "Sign-in was refused.",
    );
  });

  it("falls back to a generic message", () => {
    expect(callbackUtil.getExchangeErrorMessage(new Error("Network Error"))).toBe(
      "We could not finish signing you in.",
    );
    expect(
      callbackUtil.getExchangeErrorMessage({ response: { data: { title: "Bad Request" } } }),
    ).toBe("We could not finish signing you in.");
  });
});
