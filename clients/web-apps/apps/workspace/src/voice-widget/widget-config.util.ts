const normalizeOrigin = (value: string): string | null => {
  try {
    const url = new URL(value);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return url.origin;
  } catch {
    return null;
  }
};

const readVariables = (raw: string | null): Record<string, string> => {
  if (!raw) return {};
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    return Object.fromEntries(
      Object.entries(parsed).filter(
        (entry): entry is [string, string] => typeof entry[1] === "string",
      ),
    );
  } catch {
    return {};
  }
};

export type WidgetConfig = {
  apiKey: string;
  tenantId: string;
  hostOrigin: string;
  title: string;
  variables: Record<string, string>;
};

export type WidgetBootstrap = { config: WidgetConfig | null; issue: string | null };

export const parseWidgetBootstrap = (hash: string): WidgetBootstrap => {
  const params = new URLSearchParams(hash.startsWith("#") ? hash.slice(1) : hash);
  const apiKey = params.get("apiKey")?.trim() ?? "";
  const tenantId = params.get("tenantId")?.trim() ?? "";
  const hostOrigin = normalizeOrigin(params.get("origin") ?? "");
  const title = params.get("title")?.trim() || "Voice assistant";

  if (!apiKey || !tenantId || !hostOrigin)
    return { config: null, issue: "This voice widget is missing its API key, tenant, or origin." };

  return {
    config: {
      apiKey,
      tenantId,
      hostOrigin,
      title,
      variables: readVariables(params.get("variables")),
    },
    issue: null,
  };
};

export const readWidgetBootstrap = (): WidgetBootstrap =>
  parseWidgetBootstrap(window.location.hash);

export const closeWidget = (hostOrigin: string): void => {
  if (window.parent !== window)
    window.parent.postMessage({ type: "avintra-voice-widget:close" }, hostOrigin);
};
