// @vitest-environment jsdom
import { Tabs } from "@avplatform/ui/tabs";
import { act } from "react";
import { type Root, createRoot } from "react-dom/client";
import { FormProvider, type UseFormReturn, useForm } from "react-hook-form";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { VOICE_FIELDS } from "../../constants/voice-builder.constant";
import { VoiceHandoverSection } from "../VoiceHandoverSection";

const { managerAgents } = vi.hoisted(() => ({
  managerAgents: {
    options: [
      { value: "billing", label: "Billing" },
      { value: "draft", label: "Draft", description: "Unpublished: calls cannot reach it yet" },
    ],
    isLoading: false,
    isError: false,
  },
}));

vi.mock("../../hooks/useManagerAgentOptions.hook", () => ({
  useManagerAgentOptions: () => managerAgents,
}));

vi.mock("@/features/dynamic-config-panel", async () => ({
  ...(await import("@/features/dynamic-config-panel/components/fields-for-form/ConfigFieldCard")),
  ...(await import("@/features/dynamic-config-panel/components/fields-for-form/ResourceListField")),
}));

let container: HTMLDivElement;
let root: Root;
let form: UseFormReturn;

const Harness = ({ values }: { values: Record<string, unknown> }) => {
  form = useForm({ defaultValues: values });
  return (
    <FormProvider {...form}>
      <Tabs value="handover">
        <VoiceHandoverSection />
      </Tabs>
    </FormProvider>
  );
};

const render = (values: Record<string, unknown>) =>
  act(() => root.render(<Harness values={values} />));

const button = (name: string) =>
  container.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`);

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  managerAgents.isError = false;
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

describe("VoiceHandoverSection", () => {
  it("keeps the legacy key in step while agents are detached", () => {
    render({
      [VOICE_FIELDS.managerAgents]: ["billing", "draft"],
      [VOICE_FIELDS.managerAgent]: "billing",
    });

    act(() => button("Detach Billing")?.click());
    expect(form.getValues(VOICE_FIELDS.managerAgents)).toEqual(["draft"]);
    expect(form.getValues(VOICE_FIELDS.managerAgent)).toBe("draft");

    act(() => button("Detach Draft")?.click());
    expect(form.getValues(VOICE_FIELDS.managerAgents)).toEqual([]);
    expect(form.getValues(VOICE_FIELDS.managerAgent)).toBe("");
    expect(container.textContent).toContain("No agents attached yet.");
  });

  it("shows an agent saved only under the legacy key", () => {
    render({ [VOICE_FIELDS.managerAgents]: [], [VOICE_FIELDS.managerAgent]: "billing" });

    expect(button("Detach Billing")).not.toBeNull();
  });

  it("marks a removed agent, but not when the agents failed to load", () => {
    const values = {
      [VOICE_FIELDS.managerAgents]: ["missing"],
      [VOICE_FIELDS.managerAgent]: "missing",
    };
    render(values);
    expect(container.textContent).toContain("No longer available");

    managerAgents.isError = true;
    render(values);
    expect(container.textContent).not.toContain("No longer available");
    expect(container.textContent).toContain("Agent names could not be loaded");
  });

  it("marks escalation to do until its rule is complete", () => {
    const rule = { id: "a", label: "Billing", type: "phone", phone: { number: "+60123456789" } };
    render({
      [VOICE_FIELDS.escalationEnabled]: true,
      [VOICE_FIELDS.escalationRules]: [{ ...rule, condition: "" }],
    });
    expect(container.textContent).toContain("(to do)");

    act(() =>
      form.setValue(VOICE_FIELDS.escalationRules, [{ ...rule, condition: "Asks for a refund" }]),
    );
    expect(container.textContent).not.toContain("(to do)");
  });
});
