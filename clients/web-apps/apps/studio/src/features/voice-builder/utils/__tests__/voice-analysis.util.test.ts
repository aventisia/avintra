import { describe, expect, it } from "vitest";

import { VOICE_FIELDS } from "../../constants/voice-builder.constant";
import type { VoiceAnalysisField } from "../../types/voice-builder.type";
import { getAnalysisFieldErrors, readAnalysisResults } from "../voice-analysis.util";
import { getVoiceReadiness } from "../voice-builder.util";

const FIELD: VoiceAnalysisField = {
  id: "1",
  name: "Topic",
  type: "list",
  description: "What the call is about",
  options: ["Shipping", "Billing"],
};

const READY = {
  [VOICE_FIELDS.analysisEnabled]: true,
  [VOICE_FIELDS.analysisModel]: { provider: "openai", model: "gpt-4o-mini" },
};

const analysisCheck = (values: Record<string, unknown>) =>
  getVoiceReadiness(values).find(({ section }) => section === "analysis");

describe("analysis readiness", () => {
  it("never blocks an agent that has analysis off", () => {
    expect(analysisCheck({})?.isReady).toBe(true);
    expect(analysisCheck({ [VOICE_FIELDS.analysisCriteria]: [{ statement: "" }] })?.isReady).toBe(
      true,
    );
  });

  it("is ready once a model is picked, with every standard result ticked at first", () => {
    expect(analysisCheck(READY)?.isReady).toBe(true);
    expect(readAnalysisResults(undefined)).toHaveLength(6);
  });

  it.each([
    [
      { [VOICE_FIELDS.analysisModel]: { provider: "openai", model: "" } },
      "Pick an analysis model.",
    ],
    [
      { [VOICE_FIELDS.analysisResults]: [] },
      "Select a result, or add a success criterion or custom field.",
    ],
    [
      { [VOICE_FIELDS.analysisCriteria]: [{ id: "1", statement: " " }] },
      "Write a statement for every success criterion.",
    ],
    [{ [VOICE_FIELDS.analysisFields]: [{ ...FIELD, name: "" }] }, "Finish every custom field."],
  ])("names the first unmet step for %o", (values, hint) => {
    expect(analysisCheck({ ...READY, ...values })).toMatchObject({ isReady: false, hint });
  });
});

describe("getAnalysisFieldErrors", () => {
  it("accepts a complete field and ignores blank option lines", () => {
    expect(getAnalysisFieldErrors({ ...FIELD, options: ["A", "", "B "] }, [FIELD])).toEqual({});
  });

  it("rejects a repeated name, a missing description and repeated options", () => {
    const field = { ...FIELD, id: "2", name: " topic", description: "", options: ["A", "a "] };
    expect(Object.keys(getAnalysisFieldErrors(field, [FIELD, field]))).toEqual([
      "name",
      "description",
      "options",
    ]);
  });
});
