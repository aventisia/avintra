// @vitest-environment jsdom
import { type ReactNode, act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import ChargeSummary from "../ChargeSummary.ee";

const mutation = vi.fn();

vi.mock("@avplatform/ui", () => ({
  LoadingSpinner: () => <span />,
}));

vi.mock("@avplatform/ui/buttons", () => ({
  Button: ({
    children,
    disabled,
    onClick,
  }: {
    children?: ReactNode;
    disabled?: boolean;
    onClick?: () => void;
  }) => (
    <button type="button" disabled={disabled} onClick={onClick}>
      {children}
    </button>
  ),
}));

vi.mock("@avplatform/ui/record-sheet", () => ({
  RecordSection: ({ children, title }: { children?: ReactNode; title?: string }) => (
    <section>
      <h2>{title}</h2>
      {children}
    </section>
  ),
}));

vi.mock("@avplatform/ui/sonner", () => ({
  toast: { error: vi.fn() },
}));

vi.mock("@phosphor-icons/react", () => ({
  CalendarCheckIcon: () => <span />,
  LockSimpleIcon: () => <span />,
  WarningIcon: () => <span />,
}));

vi.mock("@/features/05-tenant-admin/tenant/constants/currency-symbol-map.ee", () => ({
  formatCurrency: (value: number) => `${value}`,
}));

vi.mock("@/features/05-tenant-admin/tenant/hooks/useChargeSummary.ee", () => ({
  useChargeSummary: () => ({
    basePrice: 10,
    tax: 1.8,
    total: 11.8,
    isTaxApplicable: true,
    topUpBreakdown: [],
    GST: 18,
  }),
}));

vi.mock("@/features/05-tenant-admin/tenant/hooks/useCreditTopUpMutation.ee", () => ({
  useCreditTopUpMutation: () => ({ isPending: false, insertCreditTopUpMutation: mutation }),
}));

vi.mock("@/features/05-tenant-admin/tenant/hooks/useInsertSubscriptionMutation.ee", () => ({
  useInsertSubscriptionMutation: () => ({ isPending: false, insertSubscriptionMutation: mutation }),
}));

vi.mock("@/features/05-tenant-admin/tenant/hooks/useScheduleFrequencyChangeMutation.ee", () => ({
  useScheduleFrequencyChangeMutation: () => ({
    isPending: false,
    scheduleFrequencyChangeMutation: mutation,
  }),
}));

vi.mock("@/features/05-tenant-admin/tenant/hooks/useFetchCurrentPlan.ee", () => ({
  useFetchCurrentPlan: () => ({
    data: { data: { currentPlan: { subscriptionId: "sub-1" } } },
  }),
}));

vi.mock("@/features/05-tenant-admin/tenant/store/overview/upgrade-plan-dialog.store.ee", () => ({
  useUpgradePlanDialogStore: () => ({ chosenPlan: null, currency: "USD", topUp: {} }),
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const plan = { id: "plan-1", name: "Starter" } as Parameters<typeof ChargeSummary>[0]["plan"];

const render = async (props: Partial<Parameters<typeof ChargeSummary>[0]> = {}) => {
  const container = document.body.appendChild(document.createElement("div"));
  await act(async () =>
    createRoot(container).render(
      <ChargeSummary plan={plan} planFrequency="monthly" billingData={undefined} {...props} />,
    ),
  );
  return container;
};

const button = (container: HTMLElement) => container.querySelector("button");

describe("ChargeSummary fit-check states", () => {
  afterEach(() => document.body.replaceChildren());

  it("shows a neutral checking state and disables payment while usage is fetched", async () => {
    const container = await render({ fitCheckPending: true });

    expect(container.textContent).to.contain("Checking current usage...");
    expect(container.textContent).not.toContain("Could not check your current usage");
    expect(container.querySelector("[role='alert']")).toBeNull();
    expect(button(container)?.disabled).toBe(true);
  });

  it("shows an error and disables payment when usage could not be checked", async () => {
    const container = await render({ fitCheckUnavailable: true });

    expect(container.querySelector("[role='alert']")?.textContent).to.contain(
      "Could not check your current usage",
    );
    expect(button(container)?.disabled).toBe(true);
  });

  it("shows the exceeded limits and disables payment when usage does not fit", async () => {
    const container = await render({
      fitProblems: [{ resource: "Spaces", message: "Spaces: 2 used, limit 1 - delete 1." }],
    });

    const alert = container.querySelector("[role='alert']");
    expect(alert?.textContent).to.contain("Your current usage exceeds the Starter plan");
    expect(alert?.textContent).to.contain("Spaces: 2 used, limit 1 - delete 1.");
    expect(alert?.textContent).to.contain(
      "Delete enough spaces and files to fit the plan, then try again.",
    );
    expect(button(container)?.disabled).toBe(true);
  });

  it("shows no warning and enables payment when usage fits", async () => {
    const container = await render();

    expect(container.querySelector("[role='alert']")).toBeNull();
    expect(container.textContent).not.toContain("Checking current usage...");
    expect(button(container)?.disabled).toBe(false);
  });
});
