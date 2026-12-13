import { getPublishStepKey } from "../utils/publish-step-key.util";

const DEV_ACCESS_GROUPS = [
  "Tools",
  "Queues",
  "Skills",
  "Key stores",
  "Knowledge bases",
  "Credentials",
] as const;
const CLONE_GROUPS = [
  "Credentials",
  "Queues",
  "Tools",
  "Knowledge bases",
  "Skills",
  "Key stores",
] as const;
const PROD_ACCESS_GROUPS = [
  "Tools",
  "Queues",
  "Skills",
  "Key stores",
  "Knowledge bases",
  "Credentials",
] as const;

/**
 * Backend phases in the order the publish reports them. The timeline renders a pending row for
 * every entry before the first event arrives, then updates each row as events come in.
 */
export const PUBLISH_STEPS = [
  {
    key: getPublishStepKey("collect"),
    label: "Collect referenced resources",
  },
  ...DEV_ACCESS_GROUPS.map((group) => ({
    key: getPublishStepKey("dev-access", group),
    label: `Check Dev access: ${group.toLowerCase()}`,
  })),
  ...CLONE_GROUPS.map((group) => ({
    key: getPublishStepKey("clone", group),
    label: `Clone Production resources: ${group.toLowerCase()}`,
  })),
  ...PROD_ACCESS_GROUPS.map((group) => ({
    key: getPublishStepKey("prod-access", group),
    label: `Check Production access: ${group.toLowerCase()}`,
  })),
  {
    key: getPublishStepKey("finalize"),
    label: "Finalize and mark published",
  },
] as const;
