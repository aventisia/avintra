// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { FormProvider, useForm } from "react-hook-form";
import { describe, expect, it, vi } from "vitest";

import { TagInputField } from "../TagInputField";

vi.mock("@/components/variable-selector/VariableSelectorWrapper", () => ({
  VariableSelectorWrapper: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock("../VariablesTrigger", () => ({ VariablesTrigger: () => null }));
vi.mock("../../../hooks/useVariableInsertion.hook", () => ({ useVariableInsertion: () => {} }));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** Types into the field, leaves it, and returns what the form then holds. */
async function typeAndLeave(name: string, text: string) {
  let read = () => ({}) as { values: string[]; isDirty: boolean };
  const Form = () => {
    const form = useForm({ defaultValues: { [name]: [] as string[] } });
    const { isDirty } = form.formState;
    read = () => ({ values: form.getValues(name), isDirty });
    return (
      <FormProvider {...form}>
        <TagInputField name={name} />
      </FormProvider>
    );
  };

  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  await act(async () => root.render(<Form />));
  const input = host.querySelector("input")!;
  const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;

  await act(async () => input.focus());
  for (const character of text) {
    const isSeparator = !input.dispatchEvent(
      new KeyboardEvent("keydown", { key: character, bubbles: true, cancelable: true }),
    );
    await act(async () => {});
    if (isSeparator) continue;
    await act(async () => {
      setValue.call(input, input.value + character);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  }
  await act(async () => input.blur());

  const result = read();
  act(() => root.unmount());
  host.remove();
  return result;
}

describe("TagInputField", () => {
  it("keeps typed text when the field is left without pressing Enter", async () => {
    expect(await typeAndLeave("Select", "subject")).toEqual({
      values: ["subject"],
      isDirty: true,
    });
  });

  it("keeps spaces inside category names and sort orders", async () => {
    expect((await typeAndLeave("Categories", "Red category")).values).toEqual(["Red category"]);
    expect((await typeAndLeave("OrderBy", "receivedDateTime desc")).values).toEqual([
      "receivedDateTime desc",
    ]);
  });

  it("still splits other lists on spaces", async () => {
    expect((await typeAndLeave("emails", "a@x.com b@x.com")).values).toEqual([
      "a@x.com",
      "b@x.com",
    ]);
  });
});
