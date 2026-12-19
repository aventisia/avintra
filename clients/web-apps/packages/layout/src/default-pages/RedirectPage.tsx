import { LoadingSpinner } from "@avplatform/ui";
import { buttonVariants } from "@avplatform/ui/buttons";
import { IS_TAURI } from "@avplatform/ui/constants";
import { cn } from "@avplatform/ui/lib";
import { getSessionEndedUrl } from "@avplatform/ui/utils/redirect-util";
import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";

import { getRedirectTarget } from "./redirect-target.util";

interface RedirectPageProps {
  appLogo: React.ReactNode;
  minimalFooter: React.ReactNode;
  className?: string;
  message?: string;
}

const getRefusedRedirectTarget = (): string =>
  IS_TAURI ? getSessionEndedUrl() : `${import.meta.env.VITE_ACCOUNTS_PATH}login`;

/**
 * RedirectPage is a React functional component that handles redirection to a specified URL
 * while displaying a loading or wait message. It also includes optional app logo and footer components.
 *
 * @param {RedirectPageProps} props - The props for the RedirectPage component.
 * @param {React.ReactNode} props.appLogo - The logo to display at the top of the page.
 * @param {React.ReactNode} props.minimalFooter - The footer to display at the bottom of the page.
 * @param {string} [props.className] - Additional CSS class names to apply to the root container.
 * @param {string} [props.message] - Loading or wait message; overrides the `msg` query parameter.
 *
 * @returns {JSX.Element} A JSX element representing the redirect page.
 *
 * @remarks
 * - The component uses the `useSearchParams` hook to extract the `url` and `msg` query parameters.
 * - If the `url` parameter is present, the component redirects the user to it using `window.location.assign`
 *   only when it is a path or an address on the current origin; anything else goes to the sign-in screen.
 * - The `msg` parameter is displayed as a loading or wait message alongside a spinner.
 * - The "Help?" link is currently hidden and can be enabled by removing the `hidden` class.
 *
 * @example
 * ```tsx
 * <RedirectPage
 *   appLogo={<AppLogo />}
 *   minimalFooter={<MinimalFooter />}
 *   className="custom-class"
 * />
 * ```
 */
const RedirectPage = ({ appLogo, minimalFooter, className, message }: RedirectPageProps) => {
  const [searchParams] = useSearchParams();
  const url = searchParams.get("url");
  const text = message ?? searchParams.get("msg"); // loading or wait message

  useEffect(() => {
    if (!url) return;

    window.location.assign(
      getRedirectTarget(url, window.location.origin, getRefusedRedirectTarget()),
    );
  }, [url]);

  return (
    <div
      className={cn(
        "flex h-screen w-full flex-col items-center justify-between p-3 pb-3 lg:w-[100%]",
        className,
      )}
    >
      <div className="flex w-full items-center justify-between p-5 xs:p-6">
        {appLogo}
        <a
          href="/help?id=redirect"
          className={cn(
            buttonVariants({ variant: "link" }),
            "text-md text-right",
            "hidden", // TODO: Hide the help for now
          )}
        >
          Help?
        </a>
      </div>
      <div className="-mt-4 flex items-center gap-3 text-body text-ink-2">
        <LoadingSpinner className="size-6 text-primary-text" />
        {text}
      </div>
      {minimalFooter}
    </div>
  );
};

export { RedirectPage };
