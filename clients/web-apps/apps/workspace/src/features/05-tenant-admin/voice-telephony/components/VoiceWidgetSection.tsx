import { Button } from "@avplatform/ui/buttons";
import { useCopyToClipboard } from "@avplatform/ui/hooks";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { Link } from "react-router-dom";

const VOICE_WIDGET_DOCS_URL = "https://docs.aventisia.com/workspace/admin/voice-widget";

/**
 * Explains the embedded voice widget and shows its install snippet.
 */
export const VoiceWidgetSection = () => {
  const { isCopied, copy } = useCopyToClipboard();
  const tenantId = useUserSessionStore((state) => state.userSession?.tenantId ?? "");
  const embedUrl = new URL(
    "voice-widget-embed.js",
    `${window.location.origin}${import.meta.env.BASE_URL}`,
  ).toString();
  const snippet = [
    `<script defer src="${embedUrl}"`,
    `  data-bff-url="/api/avintra/voice"`,
    `  data-title="Voice assistant"></script>`,
  ].join("\n");

  return (
    <section className="rounded-lg border border-line bg-surface p-4">
      <div className="mb-3">
        <h2 className="text-heading text-ink">Voice widget</h2>
        <p className="text-body-sm text-muted-foreground">
          Embed one published VoiceAgent on a customer website. The widget calls a same-origin
          Backend-for-Frontend on your server, so the API key never reaches the browser.
        </p>
      </div>

      <ol className="mb-3 list-decimal space-y-1 pl-5 text-body-sm text-ink-2">
        <li>
          Create an API key with the <strong>Voice widget</strong> permission and choose its agent,
          allowed origins, and limits under{" "}
          <Link to="/orchestrator/api-keys" className="text-primary-text hover:underline">
            API keys
          </Link>
          .
        </li>
        <li>
          Add the widget BFF to your website server with{" "}
          <code className="rounded bg-sunken px-1">AVINTRA_WIDGET_API_KEY</code>,{" "}
          <code className="rounded bg-sunken px-1">AVINTRA_TENANT_ID</code> (
          <code className="rounded bg-sunken px-1">{tenantId || "YOUR_TENANT_ID"}</code>), and{" "}
          <code className="rounded bg-sunken px-1">AVINTRA_WIDGET_ORIGINS</code> (or{" "}
          <code className="rounded bg-sunken px-1">AVINTRA_WIDGET_AGENTS</code> for multiple agents)
          set server-side. See the{" "}
          <a
            href={VOICE_WIDGET_DOCS_URL}
            target="_blank"
            rel="noreferrer"
            className="text-primary-text hover:underline"
          >
            setup guide
          </a>
          .
        </li>
        <li>
          Paste the snippet below into the site and adjust{" "}
          <code className="rounded bg-sunken px-1">data-bff-url</code> if your BFF uses another
          path.
        </li>
        <li>
          Pass host values with <code className="rounded bg-sunken px-1">data-variables</code>, a
          JSON object of the agent&apos;s declared variables.
        </li>
      </ol>

      <div className="relative rounded-md bg-sunken/80 p-3 ring-1 ring-line">
        <pre className="overflow-x-auto whitespace-pre-wrap break-all text-code text-ink-2">
          {snippet}
        </pre>
        <Button
          size="xs"
          variant="outline"
          className="absolute right-2 top-2"
          onClick={() => void copy(snippet)}
        >
          {isCopied ? "Copied" : "Copy"}
        </Button>
      </div>

      <p className="mt-3 text-body-sm text-muted-foreground">
        Never put the API key in page HTML. If you used the old{" "}
        <code className="rounded bg-sunken px-1">data-api-key</code> snippet, rotate that key after
        migrating.
      </p>
    </section>
  );
};
