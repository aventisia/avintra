import { describe, expect, it } from "vitest";

import { AI_NODE_TABS } from "../ai-node-tabs.constant";
import imageConfig from "../custom-config-json/ai-config-json/CreateImageAIAgent.json";
import textConfig from "../custom-config-json/ai-config-json/CreateInferencingAIAgent.json";
import sttConfig from "../custom-config-json/ai-config-json/CreateSTTAIAgent.json";
import ttsConfig from "../custom-config-json/ai-config-json/CreateTTSAIAgent.json";

type NodeConfig = {
  name: string;
  fields: { name: string; direction: string; category?: string }[];
};

const CONFIGS: NodeConfig[] = [textConfig, sttConfig, ttsConfig, imageConfig];

describe.each(CONFIGS)("$name tab layout", (config) => {
  const tabs = AI_NODE_TABS[config.name];
  const inputs = config.fields.filter((field) => field.direction === "Input");

  it("describes every tab its input fields use, and no other", () => {
    const categories = new Set(inputs.map((field) => field.category ?? "Inputs"));

    expect(new Set(Object.keys(tabs))).toEqual(categories);
  });

  it("frames each field once, on the tab its config puts it in", () => {
    const framed = Object.entries(tabs).flatMap(([category, tab]) =>
      tab.cards.flatMap((card) => card.fields.map((name) => ({ name, category }))),
    );

    for (const { name, category } of framed) {
      const field = inputs.find((candidate) => candidate.name === name);
      expect(field, `${name} is an input field`).toBeDefined();
      expect(field?.category ?? "Inputs").toBe(category);
    }
    expect(new Set(framed.map(({ name }) => name)).size).toBe(framed.length);
  });
});
