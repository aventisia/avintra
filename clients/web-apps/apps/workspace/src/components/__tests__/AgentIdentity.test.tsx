// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";

import { FlowVersionStatusDto } from "@/features/01-build/flows-table/dtos/flows-table-dto";

import { AgentVersion } from "../AgentIdentity";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const statuses = (...versions: FlowVersionStatusDto[]) => versions;

const render = async (props: Parameters<typeof AgentVersion>[0]) => {
  const container = document.body.appendChild(document.createElement("div"));
  await act(async () => createRoot(container).render(<AgentVersion {...props} />));
  return container;
};

describe("AgentVersion", () => {
  afterEach(() => document.body.replaceChildren());

  it("renders a single version as plain text with its update time and no history icon", async () => {
    const container = await render({
      versionNumber: 1,
      lastModifiedOn: new Date(),
      versionCount: 1,
      versionStatuses: statuses({ versionNumber: 1, status: "Published" }),
    });

    expect(container.textContent).toBe("v1");
    expect(container.querySelector("svg")).toBeNull();
    expect(container.querySelector("[tabindex='0']")).toBeNull();
    expect(container.querySelector("[title]")?.getAttribute("title")).toMatch(/^Updated /);
  });

  it("renders a zero count or missing summary as plain text with no history icon", async () => {
    const zeroContainer = await render({ versionNumber: 5, versionCount: 0, versionStatuses: [] });

    expect(zeroContainer.textContent).toBe("v5");
    expect(zeroContainer.querySelector("svg")).toBeNull();
    expect(zeroContainer.querySelector("[tabindex='0']")).toBeNull();

    const plainContainer = await render({ versionNumber: 2 });

    expect(plainContainer.textContent).toBe("v2");
    expect(plainContainer.querySelector("svg")).toBeNull();
    expect(plainContainer.querySelector("[tabindex='0']")).toBeNull();
  });

  it("shows a history icon and a focusable trigger when multiple versions exist", async () => {
    const container = await render({
      versionNumber: 4,
      lastModifiedOn: new Date(),
      versionCount: 4,
      versionStatuses: statuses(
        { versionNumber: 4, status: "Draft" },
        { versionNumber: 3, status: "Draft" },
        { versionNumber: 2, status: "Published" },
        { versionNumber: 1, status: "Disabled" },
      ),
    });

    expect(container.textContent).toBe("v4");
    expect(container.textContent).not.toContain("Draft");
    expect(container.querySelector("svg")).not.toBeNull();
    expect(container.querySelector("[tabindex='0']")).not.toBeNull();
    expect(container.querySelector("[title]")).toBeNull();
    expect(container.querySelectorAll("button")).toHaveLength(0);
  });

  it("does not add the history icon or hover card when statuses are absent", async () => {
    const container = await render({ versionNumber: 3, versionCount: 3, versionStatuses: [] });

    expect(container.textContent).toBe("v3");
    expect(container.querySelector("svg")).toBeNull();
    expect(container.querySelector("[tabindex='0']")).toBeNull();
  });

  it("opens a newest-first version-history hover card on focus and closes on blur", async () => {
    const container = await render({
      versionNumber: 4,
      versionCount: 4,
      versionStatuses: statuses(
        { versionNumber: 4, status: "Draft" },
        { versionNumber: 3, status: "Draft" },
        { versionNumber: 2, status: "Published" },
        { versionNumber: 1, status: "Disabled" },
      ),
    });
    const trigger = container.querySelector<HTMLElement>("[tabindex='0']");

    expect(trigger).not.toBeNull();

    await act(async () => {
      trigger?.focus();
      await new Promise((resolve) => setTimeout(resolve, 200));
    });

    const card = document.body.querySelector<HTMLElement>('[role="tooltip"]');

    const text = card?.textContent ?? "";

    expect(card).not.toBeNull();
    expect(trigger?.getAttribute("aria-describedby")).toBe(card?.id);
    expect(text).toContain("Version history");
    expect(text).toContain("Newest first");
    expect(text).toContain("4 total");
    expect(text).toContain("Version 4");
    expect(text).toContain("Latest");
    expect(text).toContain("Published");
    expect(text).toContain("Disabled");
    expect(text.indexOf("Version 4")).toBeLessThan(text.indexOf("Version 1"));

    await act(async () => {
      trigger?.blur();
      await new Promise((resolve) => setTimeout(resolve, 200));
    });

    expect(trigger?.getAttribute("aria-describedby")).toBeNull();
    expect(document.body.querySelector('[role="tooltip"]')).toBeNull();
  });

  it("falls back to the status list length for the hover-card total", async () => {
    const container = await render({
      versionNumber: 2,
      versionStatuses: statuses(
        { versionNumber: 2, status: "Published" },
        { versionNumber: 1, status: "Draft" },
      ),
    });
    const trigger = container.querySelector<HTMLElement>("[tabindex='0']");

    await act(async () => {
      trigger?.focus();
      await new Promise((resolve) => setTimeout(resolve, 200));
    });

    const card = document.body.querySelector<HTMLElement>('[role="tooltip"]');

    expect(card?.textContent).toContain("2 total");
    expect(card?.textContent).toContain("Version 2");
    expect(card?.textContent).toContain("Version 1");
  });

  it("renders a plain version when summary fields are absent", async () => {
    const container = await render({ versionNumber: 4 });

    expect(container.textContent).toBe("v4");
    expect(container.querySelector("svg")).toBeNull();
    expect(container.querySelector("[tabindex='0']")).toBeNull();
  });
});
