import { describe, expect, it } from "vitest";

import { formatVoiceHistoryConfig } from "./voice-history-config.util";

const section = (title: string, config: Record<string, unknown>) =>
  formatVoiceHistoryConfig(config).find((entry) => entry.title === title);

describe("formatVoiceHistoryConfig", () => {
  it("marks absent booleans as not recorded instead of off", () => {
    const options = section("Options", {});
    expect(options?.rows).toContainEqual({ label: "Preemptive generation", value: "Not recorded" });
    expect(options?.rows).toContainEqual({ label: "Recording", value: "Not recorded" });
    expect(options?.rows).toContainEqual({ label: "Consent required", value: "Not recorded" });
  });

  it("keeps explicit off distinct from absent", () => {
    const options = section("Options", {
      preemptiveGeneration: false,
      callRecording: false,
      callRecordingConsentRequired: false,
    });
    expect(options?.rows).toContainEqual({ label: "Preemptive generation", value: "Off" });
    expect(options?.rows).toContainEqual({ label: "Recording", value: "Off" });
    expect(options?.rows).toContainEqual({ label: "Consent required", value: "No" });
  });

  it("annotates tool truncation after eight tools", () => {
    const tools = Array.from({ length: 10 }, (_, index) => ({
      tool: `tool-${index}`,
      actions: [],
    }));
    const sectionTools = section("Tools", { tools });
    expect(sectionTools?.rows).toContainEqual({ label: "Tool count", value: "10" });
    expect(sectionTools?.rows).toContainEqual({ label: "More", value: "+2 more" });
  });

  it("hides not-recorded rows only when a section has recorded values", () => {
    const full = formatVoiceHistoryConfig({ agentName: "Agent", tools: [] });
    const sessionRows = full.find((entry) => entry.title === "Session")?.rows ?? [];
    expect(sessionRows.some((row) => row.value === "Not recorded")).toBe(false);

    const empty = formatVoiceHistoryConfig({ tools: [] });
    const emptySession = empty.find((entry) => entry.title === "Session")?.rows ?? [];
    expect(emptySession.length).toBeGreaterThan(0);
  });

  it("shows analysis only for calls whose settings recorded it", () => {
    const find = (config: Record<string, unknown>) =>
      formatVoiceHistoryConfig(config).find((entry) => entry.title === "Analysis")?.rows;
    expect(find({ agentName: "Agent" })).toBeUndefined();
    expect(
      find({ analysis: { enabled: true, model: { provider: "openai", model: "gpt-4o-mini" } } }),
    ).toEqual([
      { label: "Enabled", value: "Yes" },
      { label: "Model", value: "openai / gpt-4o-mini" },
    ]);
  });
});
