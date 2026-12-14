import { cn } from "@avplatform/ui/lib";
import { WarningCircleIcon } from "@phosphor-icons/react";
import { useEffect, useMemo, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";

import { type ConnectorActionDto, type ConnectorToolDto } from "../../dtos/connector-tool.dto";
import { ToolIcon } from "../ToolIcon";

type ConnectorActionsDialogProps = {
  connector: ConnectorToolDto;
  onSave: (actions: ConnectorActionDto[]) => Promise<void>;
  onClose: () => void;
};

type ActionRow = ConnectorActionDto & { isIncluded: boolean };

/**
 * Picks which operations a connector may run and whether each pauses for
 * approval. Write actions are always approval-gated.
 */
export const ConnectorActionsDialog = ({
  connector,
  onSave,
  onClose,
}: ConnectorActionsDialogProps) => {
  const [rows, setRows] = useState<ActionRow[]>([]);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const titleId = useMemo(() => `connector-actions-${connector.toolId}`, [connector.toolId]);

  useEffect(() => {
    setRows(
      connector.actions.map((action) => ({
        ...action,
        // A write action can never run without approval.
        approval: action.isReadOnly && action.approval === "auto" ? "auto" : "human",
        isIncluded: true,
      })),
    );
  }, [connector.actions]);

  const includedCount = rows.filter((row) => row.isIncluded).length;
  const toggleIncluded = (action: string, isIncluded: boolean) =>
    setRows((current) =>
      current.map((row) => (row.action === action ? { ...row, isIncluded } : row)),
    );
  const setApproval = (action: string, approval: "auto" | "human") =>
    setRows((current) =>
      current.map((row) => (row.action === action ? { ...row, approval } : row)),
    );

  const save = async () => {
    if (includedCount === 0) {
      setError("Select at least one action.");
      return;
    }
    setIsSaving(true);
    setError(null);
    try {
      await onSave(
        rows
          .filter((row) => row.isIncluded)
          .map((row) => ({
            action: row.action,
            approval: row.approval,
            method: row.method,
            summary: row.summary,
            isReadOnly: row.isReadOnly,
          })),
      );
      onClose();
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : String(saveError));
      setIsSaving(false);
    }
  };

  return (
    <CardDialog
      isOpen
      onClose={onClose}
      isDismissLocked={isSaving}
      widthClassName="w-[min(36rem,calc(100vw-2rem))]"
      mark={
        <ToolIcon
          name={connector.name}
          iconUrl={connector.iconUrl ?? undefined}
          className="size-10"
        />
      }
      eyebrow="Actions"
      title={connector.name}
      footer={
        <>
          {error ? (
            <p className="flex min-w-0 items-center gap-1.5 text-[12.5px] font-medium text-bad">
              <WarningCircleIcon className="size-4 shrink-0" />
              <span className="truncate">{error}</span>
            </p>
          ) : (
            <p className="text-[12.5px] text-muted-foreground">
              {includedCount} of {rows.length} actions allowed
            </p>
          )}
          <div className="flex shrink-0 items-center gap-2">
            <CardDialogButton onClick={onClose} disabled={isSaving}>
              Cancel
            </CardDialogButton>
            <CardDialogButton
              variant="primary"
              onClick={() => void save()}
              isBusy={isSaving}
              disabled={isSaving}
            >
              Save actions
            </CardDialogButton>
          </div>
        </>
      }
    >
      <div className="space-y-3">
        <p className="text-[12.5px] leading-5 text-muted-foreground">
          Read actions can run on their own; send, create, update and delete actions always ask for
          approval.
        </p>
        <div className="space-y-1.5">
          <p className="text-[12.5px] font-semibold text-ink-2">Allowed actions</p>
          <div className="max-h-[22rem] space-y-1.5 overflow-y-auto pr-1">
            {rows.map((row) => (
              <div
                key={row.action}
                className={cn(
                  "flex items-start gap-3 rounded-lg border px-3 py-2.5",
                  row.isIncluded ? "border-line bg-surface" : "border-line/60 bg-sunken/40",
                )}
              >
                <input
                  id={`${titleId}-${row.action}`}
                  type="checkbox"
                  checked={row.isIncluded}
                  onChange={(event) => toggleIncluded(row.action, event.target.checked)}
                  className="mt-1 size-4 shrink-0 accent-primary"
                />
                <label
                  htmlFor={`${titleId}-${row.action}`}
                  className="min-w-0 flex-1 cursor-pointer"
                >
                  <span className="flex items-center gap-2">
                    {row.method && (
                      <span className="rounded bg-sunken px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                        {row.method}
                      </span>
                    )}
                    <span className="truncate text-[13px] font-medium text-ink">
                      {row.summary || row.action}
                    </span>
                  </span>
                  <span className="block truncate font-mono text-[11px] text-muted-foreground">
                    {row.action}
                  </span>
                </label>
                <label
                  className={cn(
                    "flex shrink-0 items-center gap-1.5 text-[11.5px]",
                    row.isIncluded ? "text-ink-2" : "text-muted-foreground",
                  )}
                >
                  <input
                    type="checkbox"
                    role="switch"
                    aria-label={`Ask before ${row.summary || row.action}`}
                    checked={row.approval === "human"}
                    disabled={!row.isIncluded || !row.isReadOnly}
                    onChange={(event) =>
                      setApproval(row.action, event.target.checked ? "human" : "auto")
                    }
                    className="size-4 accent-primary disabled:opacity-60"
                  />
                  Ask first
                </label>
              </div>
            ))}
          </div>
        </div>
      </div>
    </CardDialog>
  );
};
