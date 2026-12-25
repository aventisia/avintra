import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import type { ReactNode } from "react";

import type { VoiceCatalogError } from "../../utils/voice-catalog-error.util";

const ERROR_LABELS: Record<VoiceCatalogError["kind"], string> = {
  credentials: "Credential error",
  rate_limit: "Rate limit",
  unavailable: "Catalog unavailable",
  request: "Catalog request rejected",
};

export const VoiceCatalogErrorAlert = ({
  error,
  onRetry,
}: {
  error: VoiceCatalogError;
  onRetry: () => void;
}) => (
  <div
    role="alert"
    className="flex flex-wrap items-center gap-2 rounded-lg bg-sunken px-3 py-2 text-hint text-bad"
  >
    <span>
      <span className="font-medium">{ERROR_LABELS[error.kind]}:</span> {error.message}
    </span>
    <Button type="button" variant="outline" size="xs" onClick={onRetry}>
      Retry
    </Button>
  </div>
);

export const VoiceCatalogStatusMessage = ({
  children,
  tone = "muted",
}: {
  children: ReactNode;
  tone?: "muted" | "bad";
}) => (
  <p
    role="status"
    className={cn(
      "rounded-lg bg-sunken px-3 py-2 text-hint",
      tone === "bad" ? "text-bad" : "text-muted-foreground",
    )}
  >
    {children}
  </p>
);
