import { claudeVersion, geminiVersion } from "./model-name.util";

/** How long a reasoning model thinks before it answers. */
export type ChatEffort = "low" | "medium" | "high";

const OPENAI_REASONING = /^(o\d|gpt-5)/;
const XAI_REASONING = /^grok-4\.(3|5|6|7)(?:-|$)/;
const DEEPSEEK_R1 = /^deepseek-r1/;
const QWEN_REASONING = /^(?:qwq|qwen.*thinking)/;
const GROK = /^grok/;

const stripProviderPrefix = (id: string) => id.slice(id.lastIndexOf("/") + 1);

const claudeSupportsEffort = (id: string) => {
  const version = claudeVersion(id);
  if (!version) return false;
  const { family, major, minor } = version;
  if (family === "fable" || family === "mythos") return true;
  if (family === "haiku") return major >= 5;
  return major > 4 || (major === 4 && minor >= 6);
};

const openaiSupportsEffort = (id: string) => OPENAI_REASONING.test(id) && !id.includes("chat");

const geminiSupportsEffort = (id: string) => {
  const version = geminiVersion(id);
  return !!version && (version.major >= 3 || (version.major === 2 && version.minor >= 5));
};

const xaiSupportsEffort = (id: string) => XAI_REASONING.test(stripProviderPrefix(id));

const openRouterSupportsEffort = (id: string) => {
  const model = stripProviderPrefix(id);
  return (
    DEEPSEEK_R1.test(model) ||
    QWEN_REASONING.test(model) ||
    GROK.test(model) ||
    openaiSupportsEffort(model) ||
    geminiSupportsEffort(model) ||
    model.startsWith("claude")
  );
};

/** Whether the pipeline passes an effort level to this model. */
export const modelSupportsEffort = (provider: string, modelId: string) => {
  const id = modelId.toLowerCase();
  if (provider === "anthropic") return claudeSupportsEffort(id);
  if (provider === "openai") return openaiSupportsEffort(id);
  if (provider === "googlegemini") return geminiSupportsEffort(id);
  if (provider === "xai") return xaiSupportsEffort(id);
  if (provider === "openrouter") return openRouterSupportsEffort(id);
  return false;
};
