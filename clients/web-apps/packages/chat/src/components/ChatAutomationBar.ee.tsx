import { Button } from "@avplatform/ui/buttons";
import { ArrowClockwiseIcon, CircleNotchIcon } from "@phosphor-icons/react";

import { type ChatAutomation, type ChatAutomationRun } from "../types/chat-automation.type.ee";

export type ChatAutomationBarProps = {
  sources: ChatAutomation["sources"];
  latestRun: ChatAutomation["latestRun"];
  hasRunFile: boolean;
  isShowingRun: boolean;
  onShowRun: (show: boolean) => void;
  onRun: () => void;
  isRunning: boolean;
  result?: ChatAutomationRun;
  requestError?: string;
};

const seconds = (milliseconds: number) => `${(milliseconds / 1000).toFixed(1)} s`;

/** Run again, its data sources and the last outcome, under the file's header. */
export const ChatAutomationBar = ({
  sources,
  latestRun,
  hasRunFile,
  isShowingRun,
  onShowRun,
  onRun,
  isRunning,
  result,
  requestError,
}: ChatAutomationBarProps) => {
  const error = requestError ?? result?.error;
  const stdout = result ? result.stdout : latestRun?.stdout;

  return (
    <div className="shrink-0 space-y-1.5 border-b border-line bg-sunken px-4 py-2 text-xs text-muted-foreground">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={onRun} disabled={isRunning}>
          {isRunning ? (
            <CircleNotchIcon className="animate-spin motion-reduce:animate-none" />
          ) : (
            <ArrowClockwiseIcon />
          )}
          {isRunning ? "Running…" : "Run again"}
        </Button>
        <span role="status">
          {result?.status === "failed"
            ? `Run failed after ${seconds(result.durationMs)}`
            : latestRun
              ? `Latest run ${new Date(latestRun.ranAt).toLocaleString()}, ${seconds(latestRun.durationMs)}`
              : "Not run yet"}
        </span>
        {hasRunFile && (
          <span className="ml-auto flex gap-1">
            <Button
              size="sm"
              variant={isShowingRun ? "ghost" : "secondary"}
              aria-pressed={!isShowingRun}
              onClick={() => onShowRun(false)}
            >
              Saved file
            </Button>
            <Button
              size="sm"
              variant={isShowingRun ? "secondary" : "ghost"}
              aria-pressed={isShowingRun}
              onClick={() => onShowRun(true)}
            >
              Latest run
            </Button>
          </span>
        )}
      </div>
      {error && (
        <pre role="alert" className="max-h-32 overflow-auto whitespace-pre-wrap text-bad">
          {error}
        </pre>
      )}
      <details>
        <summary className="cursor-pointer">Data sources ({sources.length})</summary>
        <ul className="max-h-40 list-disc overflow-auto pl-4">
          {sources.map((source, index) => (
            <li key={`${index}-${source.label}`}>
              {source.label}
              {source.reads.map((read, position) => (
                <div key={`${position}-${read.tool}`} className="break-all">
                  {position > 0 && "then for each: "}
                  <code>
                    {read.tool} {read.arguments}
                  </code>
                </div>
              ))}
            </li>
          ))}
        </ul>
      </details>
      {stdout && (
        <details>
          <summary className="cursor-pointer">Printed output</summary>
          <pre className="max-h-40 overflow-auto whitespace-pre-wrap">{stdout}</pre>
        </details>
      )}
    </div>
  );
};
