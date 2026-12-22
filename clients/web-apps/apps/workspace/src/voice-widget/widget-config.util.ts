const normalizeOrigin = (value: string): string | null => {
  try {
    const url = new URL(value);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return url.origin;
  } catch {
    return null;
  }
};

export type WidgetConfig = {
  hostOrigin: string;
  title: string;
};

export type WidgetBootstrap = { config: WidgetConfig | null; issue: string | null };

export const parseWidgetBootstrap = (hash: string): WidgetBootstrap => {
  const params = new URLSearchParams(hash.startsWith("#") ? hash.slice(1) : hash);
  if (params.has("apiKey") || params.has("tenantId"))
    return {
      config: null,
      issue:
        "This voice widget configuration is outdated. Update the embed snippet to use your server-side BFF.",
    };

  const hostOrigin = normalizeOrigin(params.get("origin") ?? "");
  const title = params.get("title")?.trim() || "Voice assistant";

  if (!hostOrigin) return { config: null, issue: "This voice widget is missing its host origin." };

  return {
    config: {
      hostOrigin,
      title,
    },
    issue: null,
  };
};

export const readWidgetBootstrap = (): WidgetBootstrap => {
  if (window.parent === window)
    return { config: null, issue: "This voice widget must be embedded on a host page." };
  return parseWidgetBootstrap(window.location.hash);
};

export const closeWidget = (hostOrigin: string): void => {
  if (window.parent !== window)
    window.parent.postMessage({ type: "avintra-voice-widget:close" }, hostOrigin);
};
