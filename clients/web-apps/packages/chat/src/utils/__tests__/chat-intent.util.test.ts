import { describe, expect, it } from "vitest";

import {
  findDestination,
  parseBlueprint,
  parseBlueprintFence,
  parseBuildResult,
  pickReachablePrompts,
  readBlueprintState,
} from "../chat-intent.util";

const destinations = [
  { route: "/configure/queues", label: "Queues", section: "Configure" },
  { route: "/tenant/users", label: "Users", section: "Admin console" },
];

describe("findDestination", () => {
  it("returns the page the call names", () => {
    expect(findDestination({ route: "/tenant/users" }, destinations)?.label).toBe("Users");
  });

  it("ignores routes the user can't open and malformed args", () => {
    expect(findDestination({ route: "/sa/tenants" }, destinations)).toBeNull();
    expect(findDestination({ route: "https://evil.example" }, destinations)).toBeNull();
    expect(findDestination("/tenant/users", destinations)).toBeNull();
    expect(findDestination(undefined, destinations)).toBeNull();
  });
});

describe("parseBlueprint", () => {
  it("keeps the title, summary and well-formed steps", () => {
    expect(
      parseBlueprint({
        title: " Invoice intake ",
        summary: "",
        steps: [{ title: "Watch inbox", detail: "Shared mailbox" }, { detail: "no title" }, "junk"],
      }),
    ).toEqual({
      title: "Invoice intake",
      summary: undefined,
      steps: [{ title: "Watch inbox", detail: "Shared mailbox" }],
    });
  });

  it("returns null without a title or any step", () => {
    expect(parseBlueprint({ title: "Empty", steps: [] })).toBeNull();
    expect(parseBlueprint({ steps: [{ title: "Step" }] })).toBeNull();
    expect(parseBlueprint(null)).toBeNull();
  });
});

describe("parseBlueprintFence", () => {
  it("reads a blueprint fence's JSON", () => {
    expect(
      parseBlueprintFence('{"title":"Invoices","steps":[{"title":"Watch inbox"}]}')?.title,
    ).toBe("Invoices");
  });

  it("returns null while the JSON is incomplete or not a plan", () => {
    expect(parseBlueprintFence('{"title":"Invoi')).toBeNull();
    expect(parseBlueprintFence('{"title":"No steps"}')).toBeNull();
  });
});

describe("pickReachablePrompts", () => {
  it("keeps only prompts for pages the user can open", () => {
    expect(
      pickReachablePrompts(
        [
          { prompt: "Add a user", route: "/tenant/users" },
          { prompt: "List tenants", route: "/sa/tenants" },
        ],
        destinations,
      ),
    ).toEqual(["Add a user"]);
  });
});

describe("parseBlueprint hidden characters", () => {
  it("drops text nobody can see", () => {
    const hidden = "Send\u{E0041}\u200B report";
    expect(parseBlueprint({ title: hidden, steps: [{ title: "Wait" }] })?.title).toBe(
      "Send report",
    );
  });
});

const plan = (title: string) => ({ title, steps: [{ title: "Wait" }] });
const proposal = (id: string, title: string) => ({
  id,
  role: "assistant",
  content: [
    { type: "text", text: `Plan:\n\n\`\`\`blueprint\n${JSON.stringify(plan(title))}\n\`\`\`` },
  ],
});
const build = (id: string, result: unknown) => ({
  id,
  role: "assistant",
  content: [{ type: "tool-call", toolName: "create_automation", result }],
});
const created = JSON.stringify({ automationId: "a-1", name: "First" });
const stateOf = (messages: Parameters<typeof readBlueprintState>[0], id: string, title: string) =>
  readBlueprintState(messages, id, parseBlueprint(plan(title))!);

describe("readBlueprintState", () => {
  it("offers only the newest plan", () => {
    const messages = [proposal("m1", "First"), proposal("m2", "Second")];
    expect(stateOf(messages, "m1", "First").isNewest).toBe(false);
    expect(stateOf(messages, "m2", "Second").isNewest).toBe(true);
  });

  it("marks a plan as built only when its create succeeded", () => {
    const failed = [proposal("m1", "First"), build("m2", "Step 'A': no such step.")];
    expect(stateOf(failed, "m1", "First").isBuilt).toBe(false);
    const succeeded = [proposal("m1", "First"), build("m2", created)];
    expect(stateOf(succeeded, "m1", "First").isBuilt).toBe(true);
  });

  it("warns that a changed plan makes a second automation", () => {
    const messages = [proposal("m1", "First"), build("m2", created), proposal("m3", "Second")];
    expect(stateOf(messages, "m3", "Second")).toEqual({
      isNewest: true,
      isBuilt: false,
      makesAnother: true,
    });
  });

  it("ignores a plan the user typed", () => {
    const typed = { ...proposal("u1", "Typed"), role: "user" };
    expect(stateOf([proposal("m1", "First"), typed], "m1", "First").isNewest).toBe(true);
  });
});

describe("parseBuildResult", () => {
  it("reads a finished create and nothing else", () => {
    expect(parseBuildResult(created)?.automationId).toBe("a-1");
    expect(parseBuildResult("refused")).toBeNull();
    expect(parseBuildResult(undefined)).toBeNull();
  });

  it("offers only a schedule or webhook trigger", () => {
    const withType = (type: string) =>
      JSON.stringify({ ...JSON.parse(created), trigger: { type } });
    expect(parseBuildResult(withType("webhook"))?.trigger?.type).toBe("webhook");
    expect(parseBuildResult(withType("email"))?.trigger).toBeUndefined();
  });
});
