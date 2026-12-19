import { getSameOriginPath } from "./same-origin-redirect.util";

/** The path the redirect screen may follow for `url`, or `refusedTarget` when `url` leaves `origin`. */
const getRedirectTarget = (url: string, origin: string, refusedTarget: string): string =>
  getSameOriginPath(url, origin) ?? refusedTarget;

export { getRedirectTarget };
