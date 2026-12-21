import { EmptyState, Input } from "@avplatform/ui";
import { cn } from "@avplatform/ui/lib";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import { MagnifyingGlassIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useEffect, useMemo, useState } from "react";

import { type ConnectorActionDto, type ConnectorToolDto } from "../../dtos/connector-tool.dto";
import { ComponentTypeEnum } from "../../enums/component-type-enum";
import { needsAdminOAuthApp } from "../../utils/connector-admin-app.util";
import { isConnectorReady } from "../../utils/connector-readiness.util";
import { getHttpMethodBadgeClass } from "../../utils/http-method-badge.util";
import { type ToolOperation, formatOperationName } from "../../utils/tool-operations.util";

const SEARCH_MIN_OPERATIONS = 8;

type ActionMode = "auto" | "human" | "blocked";

type ActionRow = ConnectorActionDto;

const APPROVAL_MODES: { id: ActionMode; title: string; description: string }[] = [
  { id: "auto", title: "Auto", description: "Runs immediately without asking." },
  { id: "human", title: "Ask first", description: "Pauses for your approval before running." },
  { id: "blocked", title: "Block", description: "Home chat cannot use this operation." },
];

const isReadOnlyOperation = (operation: ToolOperation, isCustom: boolean) => {
  const method = operation.method.toUpperCase();
  return !isCustom && (method === "GET" || method === "HEAD");
};

const defaultApproval = (isReadOnly: boolean): ActionMode => (isReadOnly ? "auto" : "human");

type OperationWiring = {
  entry: ConnectorToolDto;
  onSaveActions: (actions: ConnectorActionDto[]) => Promise<void>;
  onAdd: () => void;
  onConnect: () => void;
  connectBusy: boolean;
};

type OperationListProps = {
  operations: ToolOperation[];
  wiring?: OperationWiring;
};

const matchesSearch = (operation: ToolOperation, query: string) =>
  [
    operation.method,
    operation.summary,
    operation.operationId,
    formatOperationName(operation.operationId),
    operation.path,
    operation.description,
  ].some((field) => field?.toLowerCase().includes(query));

/**
 * The tool's operations with the personal Home-chat wiring overlaid: when the
 * tool is in the catalog each row has an approval dropdown (Auto / Ask first /
 * Block) that saves immediately; otherwise rows stay read-only. Connection
 * state lives in the header hero and the library cards; this header only adds,
 * connects and reports errors.
 */
export const OperationList = ({ operations, wiring }: OperationListProps) => {
  const [search, setSearch] = useState("");
  const [rows, setRows] = useState<ActionRow[]>([]);
  const [savingAction, setSavingAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const entry = wiring?.entry;
  const isAdded = Boolean(entry?.isAdded);
  const isConnected = isConnectorReady(entry);
  const needsAdmin = Boolean(entry && needsAdminOAuthApp(entry) && !isConnected);
  const isCustom = entry?.type === ComponentTypeEnum.Custom;

  useEffect(() => {
    const saved = new Map((entry?.actions ?? []).map((action) => [action.action, action]));
    setRows(
      operations.map((operation) => {
        const isReadOnly = isReadOnlyOperation(operation, isCustom);
        const existing = saved.get(operation.operationId);
        if (existing) return { ...existing, isReadOnly };
        return {
          action: operation.operationId,
          approval: defaultApproval(isReadOnly),
          method: operation.method,
          summary: operation.summary ?? operation.operationId,
          isReadOnly,
        };
      }),
    );
  }, [entry?.actions, isCustom, operations]);

  const rowByAction = useMemo(() => new Map(rows.map((row) => [row.action, row])), [rows]);
  const blockedCount = rows.filter((row) => row.approval === "blocked").length;
  const allowedCount = operations.length - blockedCount;

  const toPayload = (next: ActionRow[]): ConnectorActionDto[] =>
    next.map((row) => ({
      action: row.action,
      approval: row.approval,
      method: row.method,
      summary: row.summary,
      isReadOnly: row.isReadOnly,
    }));

  const applyMode = async (operation: ToolOperation, mode: ActionMode) => {
    if (!wiring || savingAction !== null) return;
    const previous = rows;
    const existing = previous.find((row) => row.action === operation.operationId);
    const isReadOnly = isReadOnlyOperation(operation, isCustom);
    const base: ActionRow = existing ?? {
      action: operation.operationId,
      approval: defaultApproval(isReadOnly),
      method: operation.method,
      summary: operation.summary ?? operation.operationId,
      isReadOnly,
    };
    const updated: ActionRow = { ...base, approval: mode, isReadOnly };
    const next = existing
      ? previous.map((row) => (row.action === updated.action ? updated : row))
      : [...previous, updated];
    setRows(next);
    setSavingAction(updated.action);
    setError(null);
    try {
      await wiring.onSaveActions(toPayload(next));
    } catch (saveError) {
      setRows(previous);
      setError(saveError instanceof Error ? saveError.message : String(saveError));
    } finally {
      setSavingAction(null);
    }
  };

  const query = search.trim().toLowerCase();
  const visibleOperations = query
    ? operations.filter((operation) => matchesSearch(operation, query))
    : operations;

  if (!operations.length) {
    return (
      <EmptyState
        className="rounded-lg bg-surface py-10 ring-1 ring-line"
        primaryMessage="No operations defined"
        secondaryMessage="Operations appear here once the tool has a specification or methods."
      />
    );
  }

  return (
    <section className="overflow-hidden rounded-lg bg-surface ring-1 ring-line">
      {wiring && entry && (
        <div className="space-y-2 border-b border-line px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            {isAdded ? (
              <>
                <span className="min-w-0 flex-1 text-[12px] text-muted-foreground">
                  {allowedCount} of {operations.length} actions allowed
                  {savingAction !== null ? " · Saving…" : ""}
                </span>
              </>
            ) : needsAdmin ? (
              <div className="flex flex-wrap items-center gap-2">
                <p className="flex min-w-0 flex-1 items-center gap-1.5 text-[12px] font-medium text-warn">
                  <WarningCircleIcon className="size-4 shrink-0" />
                  Ask your admin to set up this tool before connecting it.
                </p>
                <button
                  type="button"
                  disabled={wiring.connectBusy}
                  onClick={wiring.onAdd}
                  className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
                >
                  Add
                </button>
              </div>
            ) : (
              <>
                <p className="min-w-0 flex-1 text-[12.5px] text-muted-foreground">
                  Add this tool to use it from Home chat.
                </p>
                <button
                  type="button"
                  disabled={wiring.connectBusy}
                  onClick={wiring.onAdd}
                  className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
                >
                  Add
                </button>
              </>
            )}
          </div>
          {isAdded && !isConnected && !needsAdmin && (
            <div className="flex flex-wrap items-center gap-2">
              <p className="min-w-0 flex-1 text-[12.5px] text-muted-foreground">
                Connect this tool to use it from Home chat.
              </p>
              <button
                type="button"
                disabled={wiring.connectBusy}
                onClick={wiring.onConnect}
                className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
              >
                Connect
              </button>
            </div>
          )}
          {isAdded && needsAdmin && !isConnected && (
            <p className="flex items-center gap-1.5 text-[12px] font-medium text-warn">
              <WarningCircleIcon className="size-4 shrink-0" />
              Ask your admin to set up this tool before connecting it.
            </p>
          )}
          {isAdded && (
            <p className="text-[12.5px] leading-5 text-muted-foreground">
              Read-only operations run automatically by default. Writes and custom operations ask
              first; you can switch any operation to Auto, Ask first, or Block.
            </p>
          )}
          {error && (
            <p className="flex items-center gap-1.5 text-[12.5px] font-medium text-bad">
              <WarningCircleIcon className="size-4 shrink-0" />
              <span className="truncate">{error}</span>
            </p>
          )}
        </div>
      )}
      {operations.length >= SEARCH_MIN_OPERATIONS && (
        <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
          <div className="relative w-full max-w-72">
            <MagnifyingGlassIcon
              aria-hidden="true"
              className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              type="search"
              aria-label="Search operations"
              placeholder="Search operations..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              className="h-8 rounded-md pl-8 text-sm"
            />
          </div>
          {query && (
            <span className="shrink-0 text-[12px] tabular-nums text-muted-foreground">
              {visibleOperations.length} of {operations.length}
            </span>
          )}
        </div>
      )}
      {visibleOperations.length ? (
        <ul className="divide-y divide-line">
          {visibleOperations.map((operation) => {
            const row = rowByAction.get(operation.operationId);
            const wiringActive = isAdded;
            const isReadOnly = row?.isReadOnly ?? isReadOnlyOperation(operation, isCustom);
            const mode: ActionMode = row?.approval ?? defaultApproval(isReadOnly);
            return (
              <li
                key={`${operation.method} ${operation.path} ${operation.operationId}`}
                className={cn(
                  "flex items-center gap-3 px-4 py-3",
                  wiringActive && mode === "blocked" && "opacity-60",
                )}
              >
                <span
                  className={cn(
                    "mt-px w-14 shrink-0 rounded-sm py-0.5 text-center font-mono text-[10.5px] font-semibold",
                    getHttpMethodBadgeClass(operation.method),
                  )}
                >
                  {operation.method}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[13px] font-medium text-ink">
                    {operation.summary || formatOperationName(operation.operationId)}
                  </p>
                  <p
                    className="truncate font-mono text-[11.5px] text-muted-foreground"
                    title={operation.path}
                  >
                    {operation.path}
                  </p>
                  {operation.description && operation.description !== operation.summary && (
                    <p className="mt-1 line-clamp-2 text-[12px] leading-[18px] text-ink-2">
                      {operation.description}
                    </p>
                  )}
                </div>
                {wiringActive && (
                  <Select
                    value={mode}
                    onValueChange={(value) => void applyMode(operation, value as ActionMode)}
                    disabled={savingAction !== null}
                  >
                    <SelectTrigger
                      size="sm"
                      aria-label={`Approval for ${operation.summary || formatOperationName(operation.operationId)}`}
                      className="w-32 shrink-0"
                    >
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {APPROVAL_MODES.map((approval) => (
                        <SelectItem
                          key={approval.id}
                          value={approval.id}
                          size="sm"
                          description={approval.description}
                        >
                          {approval.title}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <EmptyState className="py-10" primaryMessage={`No operations match “${search.trim()}”`} />
      )}
    </section>
  );
};
