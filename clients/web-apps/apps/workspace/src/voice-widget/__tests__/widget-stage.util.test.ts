import { describe, expect, it } from "vitest";

import {
  getWidgetActivePhase,
  getWidgetEmptyHint,
  getWidgetOrbLook,
  getWidgetStatusLabel,
  getWidgetStatusTone,
} from "../widget-stage.util";

describe("getWidgetStatusLabel", () => {
  it("names the live stages Listening, Processing, and Speaking", () => {
    expect(getWidgetStatusLabel("listening", false, false, true)).toBe("Listening");
    expect(getWidgetStatusLabel("thinking", false, false, true)).toBe("Processing");
    expect(getWidgetStatusLabel("speaking", false, false, true)).toBe("Speaking");
  });

  it("prefers reconnecting and muted over the call state", () => {
    expect(getWidgetStatusLabel("speaking", true, false, true)).toBe("Reconnecting…");
    expect(getWidgetStatusLabel("listening", false, true, true)).toBe("Muted");
  });

  it("keeps the live stage when muted outside listening", () => {
    expect(getWidgetStatusLabel("thinking", false, true, true)).toBe("Processing");
    expect(getWidgetStatusLabel("speaking", false, true, true)).toBe("Speaking");
  });

  it("labels idle and terminal states", () => {
    expect(getWidgetStatusLabel("idle", false, false, false)).toBe("Ready when you are");
    expect(getWidgetStatusLabel("connecting", false, false, false)).toBe("Connecting…");
    expect(getWidgetStatusLabel("transferred", false, false, true)).toBe(
      "A person is handling this call",
    );
    expect(getWidgetStatusLabel("ended", false, false, false)).toBe("Call ended");
    expect(getWidgetStatusLabel("error", false, false, false)).toBe("Could not connect");
  });
});

describe("getWidgetStatusTone", () => {
  it("marks errors, reconnects, mutes, and idle distinctly", () => {
    expect(getWidgetStatusTone("error", false, false, false)).toBe("bad");
    expect(getWidgetStatusTone("speaking", true, false, true)).toBe("warn");
    expect(getWidgetStatusTone("listening", false, true, true)).toBe("muted");
    expect(getWidgetStatusTone("idle", false, false, false)).toBe("idle");
    expect(getWidgetStatusTone("connecting", false, false, false)).toBe("live");
    expect(getWidgetStatusTone("transferred", false, false, true)).toBe("live");
    expect(getWidgetStatusTone("listening", false, false, true)).toBe("live");
  });

  it("stays live when muted outside listening", () => {
    expect(getWidgetStatusTone("thinking", false, true, true)).toBe("live");
    expect(getWidgetStatusTone("speaking", false, true, true)).toBe("live");
  });
});

describe("getWidgetOrbLook", () => {
  it("falls back to neutral only for a muted listening call", () => {
    expect(getWidgetOrbLook("listening", true, true)).toBe("muted");
    expect(getWidgetOrbLook("thinking", true, true)).toBe("thinking");
    expect(getWidgetOrbLook("speaking", true, true)).toBe("speaking");
    expect(getWidgetOrbLook("connecting", false, false)).toBe("connecting");
    expect(getWidgetOrbLook("transferred", false, true)).toBe("transferred");
    expect(getWidgetOrbLook("ended", false, false)).toBe("ended");
    expect(getWidgetOrbLook("error", false, false)).toBe("error");
    expect(getWidgetOrbLook("listening", false, true)).toBe("listening");
  });
});

describe("getWidgetActivePhase", () => {
  it("lights the matching live stage", () => {
    expect(getWidgetActivePhase("listening", false, true, false)).toBe("listening");
    expect(getWidgetActivePhase("thinking", false, true, false)).toBe("thinking");
    expect(getWidgetActivePhase("speaking", false, true, false)).toBe("speaking");
  });

  it("clears the track when idle, muted, reconnecting, or terminal", () => {
    expect(getWidgetActivePhase("idle", false, false, false)).toBeNull();
    expect(getWidgetActivePhase("connecting", false, true, false)).toBeNull();
    expect(getWidgetActivePhase("error", false, true, false)).toBeNull();
    expect(getWidgetActivePhase("listening", true, true, false)).toBeNull();
    expect(getWidgetActivePhase("speaking", false, true, true)).toBeNull();
    expect(getWidgetActivePhase("transferred", false, true, false)).toBeNull();
    expect(getWidgetActivePhase("ended", false, false, false)).toBeNull();
  });
});

describe("getWidgetEmptyHint", () => {
  it("describes the live stages and the idle prompt", () => {
    expect(getWidgetEmptyHint("connecting", "Nova")).toContain("Connecting");
    expect(getWidgetEmptyHint("listening", "Nova")).toContain("listening");
    expect(getWidgetEmptyHint("thinking", "Nova")).toContain("processing");
    expect(getWidgetEmptyHint("speaking", "Nova")).toContain("speaking");
    expect(getWidgetEmptyHint("transferred", "Nova")).toContain("person");
    expect(getWidgetEmptyHint("ended", "Nova")).toContain("Start again");
    expect(getWidgetEmptyHint("error", "Nova")).toContain("Call again");
    expect(getWidgetEmptyHint("idle", "Nova")).toContain("Start a call");
  });
});
