import { claudeVersion, geminiVersion } from "./model-name.util";

const OPENAI_SEARCH = /^(gpt-4o|gpt-4\.1|gpt-5|o3|o4)/;
const GROK = /^grok/;

const stripProviderPrefix = (id: string) => id.slice(id.lastIndexOf("/") + 1);

const claudeSupportsWebSearch = (id: string) => {
  const version = claudeVersion(id);
  return (
    !!version && (version.family === "fable" || version.family === "mythos" || version.major >= 4)
  );
};

const geminiSupportsWebSearch = (id: string) => {
  const version = geminiVersion(id);
  return !!version && version.major >= 3;
};

/** Whether the provider's built-in web search can run for this model. */
export const modelSupportsWebSearch = (provider: string, modelId: string) => {
  const id = modelId.toLowerCase();
  if (provider === "anthropic") return claudeSupportsWebSearch(id);
  if (provider === "openai") {
    return OPENAI_SEARCH.test(id) && !id.includes("nano") && !id.includes("chat");
  }
  if (provider === "googlegemini") return geminiSupportsWebSearch(id);
  if (provider === "xai") return GROK.test(stripProviderPrefix(id));
  if (provider === "openrouter") return id.trim().length > 0;
  return false;
};
