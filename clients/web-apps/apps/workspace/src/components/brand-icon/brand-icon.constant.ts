export const DEFAULT_BRAND_ICON_PATH = "/brand-img/default-provider.svg";

/** Turns a public icon path into a URL under the workspace base path. */
export const getBrandIconUrl = (iconPath: string): string =>
  (import.meta.env.VITE_WORKSPACE_PATH?.replace(/\/$/, "") ?? "") + iconPath;

export const INVERT_IN_DARK_ICON_PATHS: ReadonlySet<string> = new Set(
  [
    "aiml",
    "aiohttp",
    "alibaba",
    "clarifai",
    "deepgram",
    "docker",
    "elevenlabs",
    "friendliai",
    "github",
    "github-copilot",
    "heroku",
    "lambda",
    "langflow",
    "langgraph",
    "lmstudio",
    "meta",
    "milvus",
    "nano",
    "nvidia",
    "openai",
    "openrouter",
    "ovhcloud",
    "perplexity",
    "poe",
    "postgresql",
    "recraft",
    "replicate",
    "sap",
    "scaleway",
    "snowflake",
    "topaz",
    "v0",
    "watsonx",
    "xai",
    "xiaomi_mimo",
  ]
    .map((name) => `/brand-img/${name}.svg`)
    .concat("/assets/Database.svg")
    .concat(
      ["baseten", "deepinfra", "gradient", "novita", "nscale", "parasail"].map(
        (name) => `/brand-img/${name}.png`,
      ),
    ),
);

export const DARK_ICON_VARIANT_PATHS: Readonly<Record<string, string>> = {
  "/brand-img/aws.svg": "/brand-img/aws-dark.svg",
  "/brand-img/mistral.svg": "/brand-img/mistral-dark.svg",
  ...Object.fromEntries(
    ["cerebras", "cohere", "featherless-ai", "fireworks-ai", "nebius", "sambanova"].map((name) => [
      `/brand-img/${name}.png`,
      `/brand-img/${name}-dark.png`,
    ]),
  ),
};
