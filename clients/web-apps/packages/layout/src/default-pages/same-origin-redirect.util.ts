const hasControlCharacter = (value: string): boolean =>
  Array.from(value).some((character) => {
    const code = character.charCodeAt(0);
    return code <= 0x1f || code === 0x7f;
  });

const isSchemeRelative = (path: string): boolean => path.startsWith("//") || path.startsWith("/\\");

/**
 * Returns the already-decoded `address` as a path on `origin` when it is a safe same-app address, and
 * `null` otherwise.
 *
 * @remarks
 * An absolute URL is accepted only when it points at `origin` without credentials; it is then reduced
 * to its path. Protocol-relative paths, backslash tricks, control characters and paths that dot
 * segments collapse into `//host` are rejected.
 */
const getSameOriginPath = (address: string, origin: string): string | null => {
  if (!address || hasControlCharacter(address)) return null;

  let url: URL;
  try {
    if (address.startsWith("/")) {
      if (isSchemeRelative(address)) return null;
      url = new URL(address, origin);
    } else {
      url = new URL(address);
      if (url.username || url.password) return null;
    }
  } catch {
    return null;
  }

  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  if (url.origin !== origin) return null;

  const path = `${url.pathname}${url.search}${url.hash}`;
  return isSchemeRelative(path) ? null : path;
};

/**
 * Returns `redirect`, a possibly percent-encoded query value, as a path on `origin` when it is a safe
 * same-app redirect, and `null` otherwise, so a crafted `redirect` query parameter can never send the
 * user to another site.
 */
const getSameOriginRedirectPath = (redirect: string | null, origin: string): string | null => {
  if (!redirect) return null;

  try {
    return getSameOriginPath(decodeURIComponent(redirect), origin);
  } catch {
    return null;
  }
};

export { getSameOriginPath, getSameOriginRedirectPath };
