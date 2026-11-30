import { LoadingSpinner } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";

import { AuthShell, AuthStepLayout } from "@/features/auth";

import { useDesktopSignIn } from "../hooks/useDesktopSignIn.hook";
import { useRestoreDesktopSession } from "../hooks/useRestoreDesktopSession.hook";

const goToCallbackUrl = (url: string) => window.location.assign(url);

/** The desktop window's only sign-in screen: restores a live session or starts a browser sign-in. */
const DesktopSignIn = () => {
  const restoreState = useRestoreDesktopSession();
  const { attempt, isStarting, error, start, cancel, openBrowserAgain } =
    useDesktopSignIn(goToCallbackUrl);

  if (restoreState === "restoring") {
    return (
      <AuthShell>
        <div
          role="status"
          className="flex w-full max-w-[360px] items-center gap-3 text-body text-ink-2"
        >
          <LoadingSpinner className="size-5 text-live" />
          Checking your session…
        </div>
      </AuthShell>
    );
  }

  if (attempt) {
    return (
      <AuthShell>
        <AuthStepLayout
          title="Waiting for your browser"
          description="Finish signing in in your browser. This window continues on its own."
        >
          <Button type="button" className="w-full" onClick={() => void openBrowserAgain()}>
            Open browser again
          </Button>
          <Button type="button" variant="outline" className="w-full" onClick={() => void cancel()}>
            Cancel
          </Button>
        </AuthStepLayout>
      </AuthShell>
    );
  }

  return (
    <AuthShell>
      <AuthStepLayout
        title="Sign in to Avintra"
        description="Sign in through your browser. This window continues on its own once you are done."
      >
        {error ? <p className="text-hint text-bad">{error}</p> : null}
        <Button
          type="button"
          size="lg"
          className="w-full"
          disabled={isStarting}
          onClick={() => void start()}
        >
          {isStarting ? "Opening your browser…" : "Sign in with your browser"}
        </Button>
      </AuthStepLayout>
    </AuthShell>
  );
};

export { DesktopSignIn };
