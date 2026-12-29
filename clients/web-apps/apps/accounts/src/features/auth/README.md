# Auth

Sign-in, sign-up and password reset as one flow. `/login`, `/create-account` and `/reset-pwd` all
render `AuthMain` with a different `intent`; the steps and the store are shared.

## Steps

`useAuthStore` holds the current step, the email, and any open code challenge. It lives outside the
routes on purpose, so the social callback screen can hand a code challenge to `/login`.

| Step           | Shows                                                                                                                                                                                                           |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `start`        | Google and GitHub first, then "Continue with email". The email form opens on its own after "change email", or when email was this browser's last method.                                                        |
| `password`     | An existing account's password. "Forgot password?" emails a reset code in place.                                                                                                                                |
| `create`       | A new email's password, with the rules ticked off as they are met.                                                                                                                                              |
| `code`         | Every six-digit code: sign-up, password reset, two-step and linking a provider to an existing account. For a two-step challenge it shows an email code or asks for the code from an enrolled authenticator app. |
| `new-password` | The new password after a verified reset code.                                                                                                                                                                   |
| `social-only`  | A passwordless account with a linked provider: its provider button and "Set a password", which emails a reset code and sets the first password after the code is verified.                                      |
| `set-password` | An account with no password and no provider: "Send code" starts the password reset instead of asking for a password.                                                                                            |

Continuing with an email asks the backend what it belongs to (`useDiscoverAccountMutation`): single
sign-on and accounts with a password and a linked provider redirect straight away, a passwordless
provider account goes to `social-only`, a passwordless account without a provider goes to
`set-password`, an existing password account goes to `password`, and an unknown email goes to
`create`. Sign-in and sign-up therefore reach the same screens; the route only changes the start copy
and the story panel.

A rejected password or code stays on its step with the reason under the field.

## Two-factor sign-in

The backend answers the sign-in step with an explicit challenge: `method` is `Authenticator` when
the account has an enrolled authenticator app, otherwise `Email`. Both carry a `challengeId`; the
email method also carries the emailed `verificationCodeId`.

- **Email:** the `code` step asks for the emailed code and shows "Resend code". Resending calls
  `POST /auth/two-factor/email-fallback` with the same `challengeId`, so it sends a fresh code for the
  same sign-in attempt.
- **Authenticator:** the `code` step asks for the code from the authenticator app, shows no resend
  action, and submits to `POST /auth/verify-authenticator-code` with the `challengeId`. A wrong or
  expired code stays on the step with the backend message.
- **Use email code instead:** shown only on the authenticator challenge. It calls the same
  `POST /auth/two-factor/email-fallback` endpoint for the open challenge, which sends a fresh email
  code and switches the challenge to the `Email` method; the app keeps the provider, redirect,
  paid-plan intent, currency and frequency in its sign-in state.

## Social sign-in

The provider buttons are offered normally, including during a desktop sign-in. The button this
browser last signed in with carries a "Last used" tag.

The provider returns to `/accounts/sso-redirect`, whose `state` starts with `social.`. `SsoRedirectMain`
calls `GET auth/social/callback` and `useCompleteSocialSignIn` routes the answer:

- `SignedIn`: the session is stored and the browser goes to onboarding when the session reports a
  pending tenant setup or no active subscription, or when a paid plan was chosen; otherwise to the
  same-origin page it started from, or the default app. Onboarding keeps the server-confirmed plan
  flag and the chosen currency and frequency.
- `TwoFARequired` and `LinkCodeRequired`: the `code` step on `/login`; a verified code lands like
  `SignedIn`. A `TwoFARequired` outcome follows the same authenticator-or-email method rule as password
  sign-in and keeps the provider, redirect, paid-plan intent, currency and frequency through "Use email
  code instead".
- `SsoRequired`: the browser goes to the tenant's single sign-on URL. The paid-plan flag, currency
  and frequency are remembered for that Entra state, so onboarding keeps them when single sign-on
  returns.

The provider round trip remembers the paid-plan flag, currency and frequency in the backend state and
returns them in every callback outcome; the app carries them through the two-step and link-code
challenges and the single sign-on handoff, so onboarding is rebuilt with the same choices.

A failure shows the backend's own message. A provider `error` is always reported as the neutral
`Sign-in was cancelled.`, so no provider text reaches the page.

## Redirects

Password, two-step and existing-session sign-ins honour a `redirect` query parameter only when it
points at this origin (`resolvePostLoginDestination`); anything else goes to the default app.

## Desktop sign-in

`/accounts/desktop/sign-in` is the desktop window's only sign-in screen; a plain browser is redirected
from it to `/login`. It first checks the webview's session on the service origin silently:

- A live session whose tenant setup and plan are finished opens the workspace directly, with no
  browser round trip and no fresh-login marker.
- No session, an expired one, or onboarding/plan still pending shows the "Sign in with your browser"
  button.

Choosing the button opens `/accounts/login` in the default browser with `intent=desktop` plus the
attempt's `state`, `challenge`, `port` and `computer`, and switches the same screen to its waiting
state, where "Open browser again" re-opens the link and "Cancel" abandons the attempt. The intent is
kept in the tab, so it survives the provider round trip and onboarding.

With the intent present:

- `state`, `challenge` and `port` must have the shape the desktop app sends (20–128 URL-safe
  characters, and a port from 1 to 65535); a link that does not is refused before anything is
  minted.
- `computer` is a display-only label: control characters are stripped, it is cut to 64 characters,
  and it is never sent to the backend.
- "Create an account" is not offered; the desktop app signs in to existing accounts only.
- A browser that is already signed in goes straight to the confirmation, where "Use a different
  account" shows the credentials again without signing anything.
- After any tenant setup or plan purchase the person still confirms first.
- Confirmation ("Sign in to Avintra Desktop as `<email>` on `<computer>`") mints a single-use code
  and navigates the browser to the app's loopback listener, which redirects to a branded
  `/accounts/desktop/returned` page saying "You can return to the desktop app"; a failure shows the
  backend's own message and signs nothing.
- The app then opens `/accounts/desktop/callback`, which reads the code from the URL fragment,
  clears the fragment before anything else, exchanges it for a session and opens the workspace.

Sign-out and session expiry return to `/accounts/desktop/sign-in`, so the desktop shell's
service-address and updater steps are not re-run. Inside the desktop window, only
`/desktop/sign-in`, `/desktop/callback` and the transient `/redirect` loader render; every other
accounts route redirects to `/desktop/sign-in`.
