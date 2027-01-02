import type { ComponentType } from "react";

/** The tool the landing chat calls to offer the user a page. */
export const NAVIGATE_TOOL_NAME = "workspace_navigate";

/** A page the chat may send the user to. */
export type ChatDestinationOption = {
  route: string;
  label: string;
  /** The area the page belongs to, such as "Configure". */
  section: string;
  icon?: ComponentType<{ className?: string }>;
};

/** The tool a build turn calls to create the automation of a clicked Blueprint. */
export const CREATE_AUTOMATION_TOOL_NAME = "create_automation";

/** A plan the chat proposes before building anything. */
export type ChatBlueprint = {
  type?: string;
  typeReason?: string;
  title: string;
  summary?: string;
  schedule?: string;
  systems?: string[];
  steps: { title: string; detail?: string }[];
};

/** A setting of a built automation that a person still has to fill. */
export type ChatSetupItem = {
  stepId: string;
  step: string;
  setting: string;
  /** The setting's name, present for a credential that can be picked here. */
  key?: string | null;
  credentialType?: string | null;
};

/** The start a build turn asked for; the user saves it in the trigger dialog. */
export type ChatBuildTrigger = {
  type: "schedule" | "webhook";
  frequency?: string;
  interval?: number;
  atTime?: string;
  weekdays?: number[];
  monthDays?: number[];
  timezone?: string;
};

/** What a build turn created. */
export type ChatBuildResult = {
  automationId: string;
  versionId?: string;
  versionNumber?: number;
  name: string;
  alreadyBuilt?: boolean;
  stillToSetUp?: ChatSetupItem[];
  trigger?: ChatBuildTrigger | null;
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;

// IMPORTANT NOTE: characters nobody can see must not reach the model that builds from this text.
const HIDDEN_CHARACTERS =
  /[\u{E0100}-\u{E01EF}\u00AD\u061C\u200B\u200E\u200F\u2060-\u2064\u202A-\u202E\u2066-\u2069\uFEFF\u{E0000}-\u{E007F}]/gu;

const readText = (value: unknown) =>
  (typeof value === "string" && value.replace(HIDDEN_CHARACTERS, "").trim()) || undefined;

/** Finds the page a navigate call names; routes the user can't open are ignored. */
export const findDestination = (args: unknown, destinations: readonly ChatDestinationOption[]) => {
  const route = isRecord(args) ? args.route : undefined;
  return destinations.find((destination) => destination.route === route) ?? null;
};

/** Reads a blueprint data part, dropping malformed steps; null when nothing usable remains. */
export const parseBlueprint = (data: unknown): ChatBlueprint | null => {
  if (!isRecord(data) || !Array.isArray(data.steps)) return null;
  const title = readText(data.title);
  const steps = data.steps.flatMap((step) => {
    const stepTitle = isRecord(step) ? readText(step.title) : undefined;
    return stepTitle && isRecord(step) ? [{ title: stepTitle, detail: readText(step.detail) }] : [];
  });
  if (!title || steps.length === 0) return null;
  const systems = Array.isArray(data.systems)
    ? data.systems.flatMap((system) => readText(system) ?? [])
    : [];
  return {
    type: readText(data.type)?.toLowerCase(),
    typeReason: readText(data.typeReason),
    title,
    summary: readText(data.summary),
    schedule: readText(data.schedule),
    systems: systems.length > 0 ? systems : undefined,
    steps,
  };
};

/** Reads a create call's result; null while it runs or when it failed. */
export const parseBuildResult = (result: unknown): ChatBuildResult | null => {
  let data = result;
  if (typeof result === "string") {
    try {
      data = JSON.parse(result);
    } catch {
      return null;
    }
  }
  if (!isRecord(data) || typeof data.automationId !== "string" || typeof data.name !== "string") {
    return null;
  }
  const type = isRecord(data.trigger) ? data.trigger.type : undefined;
  const trigger = type === "schedule" || type === "webhook" ? data.trigger : undefined;
  return { ...data, trigger } as ChatBuildResult;
};

type BuildMessage = {
  id: string;
  role: string;
  content: readonly { type: string; text?: string; toolName?: string; result?: unknown }[];
};

const BLUEPRINT_FENCE = /```blueprint[^\n]*\n([\s\S]*?)```/g;

/**
 * Where a Blueprint stands in its chat: only the newest one may be created, once, and one that
 * follows an earlier build makes a second automation.
 */
export const readBlueprintState = (
  messages: readonly BuildMessage[],
  messageId: string,
  blueprint: ChatBlueprint,
) => {
  const key = JSON.stringify(blueprint);
  let newest: { messageId: string; key: string } | null = null;
  const built = new Set<string>();

  for (const message of messages) {
    if (message.role !== "assistant") continue;
    for (const part of message.content) {
      if (part.type === "text") {
        for (const [, code] of part.text?.matchAll(BLUEPRINT_FENCE) ?? []) {
          const found = parseBlueprintFence(code);
          if (found) newest = { messageId: message.id, key: JSON.stringify(found) };
        }
      } else if (
        part.type === "tool-call" &&
        part.toolName === CREATE_AUTOMATION_TOOL_NAME &&
        parseBuildResult(part.result) &&
        newest
      ) {
        built.add(newest.key);
      }
    }
  }

  return {
    isNewest: newest?.messageId === messageId && newest.key === key,
    isBuilt: built.has(key),
    makesAnother: built.size > 0 && !built.has(key),
  };
};

/** Reads a ```blueprint fence's JSON; null while it is incomplete or when it isn't a plan. */
export const parseBlueprintFence = (code: string): ChatBlueprint | null => {
  try {
    return parseBlueprint(JSON.parse(code));
  } catch {
    return null;
  }
};

/** Keeps the starter prompts whose page the user can open. */
export const pickReachablePrompts = (
  candidates: readonly { prompt: string; route: string }[],
  destinations: readonly ChatDestinationOption[],
) => {
  const routes = new Set(destinations.map((destination) => destination.route));
  return candidates.filter((candidate) => routes.has(candidate.route)).map(({ prompt }) => prompt);
};
