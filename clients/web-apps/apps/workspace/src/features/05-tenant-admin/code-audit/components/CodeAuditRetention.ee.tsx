import { Input } from "@avplatform/ui";
import { Alert } from "@avplatform/ui/alert";
import { Button } from "@avplatform/ui/buttons";
import { WarningCircleIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import {
  CODE_AUDIT_DEFAULT_RETENTION_DAYS,
  CODE_AUDIT_MAX_RETENTION_DAYS,
  CODE_AUDIT_MIN_RETENTION_DAYS,
} from "../constants/code-audit.constant.ee";
import { useCodeAuditRetention } from "../hooks/useCodeAuditTrail.hook.ee";

export const CodeAuditRetention = () => {
  const { query: retentionQuery, saveMutation } = useCodeAuditRetention();

  const [retentionInput, setRetentionInput] = useState("");
  const [retentionInitialized, setRetentionInitialized] = useState(false);
  useEffect(() => {
    if (!retentionInitialized && retentionQuery.data?.data) {
      setRetentionInput(String(retentionQuery.data.data.retentionDays));
      setRetentionInitialized(true);
    }
  }, [retentionInitialized, retentionQuery.data]);

  const parsedRetention = Number(retentionInput);
  const retentionValid =
    retentionInput.trim() !== "" &&
    Number.isInteger(parsedRetention) &&
    parsedRetention >= CODE_AUDIT_MIN_RETENTION_DAYS &&
    parsedRetention <= CODE_AUDIT_MAX_RETENTION_DAYS;

  return (
    <section className="space-y-2">
      <h3 className="font-mono text-[11px] uppercase text-muted-foreground">Retention</h3>
      <div className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-surface p-3">
        <div className="space-y-1.5">
          <label className="text-body-sm text-muted-foreground" htmlFor="code-audit-retention">
            Keep entries for (days)
          </label>
          <Input
            id="code-audit-retention"
            type="number"
            min={CODE_AUDIT_MIN_RETENTION_DAYS}
            max={CODE_AUDIT_MAX_RETENTION_DAYS}
            value={retentionInput}
            className="w-36"
            onChange={(event) => setRetentionInput(event.target.value)}
          />
        </div>
        <Button
          disabled={!retentionValid || saveMutation.isPending}
          onClick={() => saveMutation.mutate(parsedRetention)}
        >
          {saveMutation.isPending ? "Saving..." : "Save retention"}
        </Button>
        <p className="max-w-md text-body-sm text-muted-foreground">
          Default {CODE_AUDIT_DEFAULT_RETENTION_DAYS} days (1 to {CODE_AUDIT_MAX_RETENTION_DAYS}). A
          daily cleanup removes entries older than this.
        </p>
      </div>
      {retentionQuery.isError && (
        <Alert
          variant="destructive"
          icon={WarningCircleIcon}
          title="Couldn't load retention"
          description="Reload the page to try again before changing the retention period."
        />
      )}
      {!retentionQuery.isLoading &&
        !retentionQuery.isError &&
        !retentionValid &&
        retentionInput.trim() !== "" && (
          <p role="alert" className="text-body-sm text-bad">
            Enter a whole number of days between {CODE_AUDIT_MIN_RETENTION_DAYS} and{" "}
            {CODE_AUDIT_MAX_RETENTION_DAYS}.
          </p>
        )}
    </section>
  );
};
