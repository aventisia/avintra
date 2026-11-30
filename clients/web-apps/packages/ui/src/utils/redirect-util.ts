import { IS_TAURI, SESSION_EXPIRED_LS_KEY } from "@avplatform/ui/constants";

/**
 * Returns the accounts sign-in screen, where a Tauri webview goes back to for a fresh sign-in.
 *
 * @remarks
 * The sign-in screens are served by the accounts app on the service origin, so a session that
 * ends returns there directly instead of the desktop shell's setup screens.
 */
export function getSessionEndedUrl(): string {
  return `${import.meta.env.VITE_ACCOUNTS_PATH}desktop/sign-in`;
}

/**
 * Redirects the user to the login page if a 401 Unauthorized response is detected.
 *
 * This function sets a local storage item "sessionExpired" to "true" to indicate that the session has expired.
 * It then redirects the user to the login page after a delay of 1 seconds, but only if the application is not in development mode.
 *
 * The login URL is retrieved from the environment variable `VITE_ACCOUNTS_PATH`.
 */
export function redirectToLoginOn401Util() {
  // Set identifier that session has expired
  localStorage.setItem(SESSION_EXPIRED_LS_KEY, "true");

  // Redirect to login page after 1 second if not in development mode
  setTimeout(() => {
    // IMPORTANT NOTE: a Tauri webview returns to the accounts sign-in screen; only a plain browser
    // goes to the web login page.
    if (IS_TAURI) {
      window.location.assign(getSessionEndedUrl());
      return;
    }

    //Add current url as redirect query param
    const { href, pathname } = window.location;
    const isLogin = pathname.includes("/login");

    const accountsBase = import.meta.env.VITE_ACCOUNTS_PATH;

    const base = `${accountsBase}login`;

    const url = isLogin ? base : `${base}?redirect=${encodeURIComponent(href)}`;

    window.location.assign(url);
  }, 1000);
}
