export const DEFAULT_BRAND_ICON_PATH = "/brand-img/default-provider.svg";

/** Turns a public icon path into a URL under the workspace base path. */
export const getBrandIconUrl = (iconPath: string): string =>
  (import.meta.env.VITE_WORKSPACE_PATH?.replace(/\/$/, "") ?? "") + iconPath;
