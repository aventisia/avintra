import { afterEach, describe, expect, it, vi } from "vitest";

import { captureOptionsFor, checkMicrophoneAccess, toMicrophoneError } from "./voice-capture.util";

const domError = (name: string) => Object.assign(new Error(name), { name });

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("captureOptionsFor", () => {
  it("turns browser processing on for auto", () => {
    expect(captureOptionsFor("auto")).toEqual({
      noiseSuppression: true,
      echoCancellation: true,
      autoGainControl: true,
    });
  });

  it("keeps echo cancellation on when suppression is off", () => {
    expect(captureOptionsFor("none")).toEqual({
      noiseSuppression: false,
      echoCancellation: true,
      autoGainControl: false,
    });
  });
});

describe("captureOptionsFor standard", () => {
  it("leaves suppression to the server and keeps the caller's level steady", () => {
    expect(captureOptionsFor("standard")).toEqual({
      noiseSuppression: false,
      echoCancellation: true,
      autoGainControl: true,
    });
  });
});

describe("toMicrophoneError", () => {
  it("tells a blocked, missing, and busy microphone apart", () => {
    const blocked = toMicrophoneError(domError("NotAllowedError"));
    const missing = toMicrophoneError(domError("NotFoundError"));
    const busy = toMicrophoneError(domError("NotReadableError"));

    expect(blocked.code).toBe("microphone_blocked");
    expect(missing.code).toBe("microphone_not_found");
    expect(busy.code).toBe("microphone_busy");
    expect(new Set([blocked.message, missing.message, busy.message]).size).toBe(3);
  });
});

describe("checkMicrophoneAccess", () => {
  it("releases the probe stream once access is granted", async () => {
    const stop = vi.fn();
    vi.stubGlobal("navigator", {
      mediaDevices: { getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop }] })) },
    });

    await expect(checkMicrophoneAccess()).resolves.toBeNull();
    expect(stop).toHaveBeenCalled();
  });

  it("reports why the microphone cannot be used", async () => {
    vi.stubGlobal("navigator", {
      mediaDevices: {
        getUserMedia: vi.fn(async () => {
          throw domError("NotAllowedError");
        }),
      },
    });

    expect((await checkMicrophoneAccess())?.code).toBe("microphone_blocked");
  });

  it("reports a browser without microphone support", async () => {
    vi.stubGlobal("navigator", {});

    expect((await checkMicrophoneAccess())?.code).toBe("microphone_unavailable");
  });
});
