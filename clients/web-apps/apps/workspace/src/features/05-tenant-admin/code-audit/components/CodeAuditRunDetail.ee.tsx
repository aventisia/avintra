import { Alert } from "@avplatform/ui/alert";
import { Badge } from "@avplatform/ui/badge";
import { formatDate } from "@avplatform/ui/utils";
import { WarningCircleIcon } from "@phosphor-icons/react";

import type { CodeAuditEntryDetailDto } from "../dtos/code-audit.dto.ee";
import {
  formatDurationMs,
  getOutcomeBadgeVariant,
  getOutcomeLabel,
  getPersonName,
  getSourceLabel,
} from "../utils/code-audit.util.ee";

const CodeBlock = ({ title, code }: { title: string; code: string }) => (
  <div className="space-y-1.5">
    <p className="font-mono text-label uppercase text-muted-foreground">{title}</p>
    <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-md border border-line bg-sunken p-3 font-mono text-[12px] leading-relaxed text-ink-2">
      {code}
    </pre>
  </div>
);

export const CodeAuditRunDetail = ({ detail }: { detail: CodeAuditEntryDetailDto }) => (
  <div className="space-y-4">
    <div className="flex flex-wrap items-center gap-2 text-body-sm text-muted-foreground">
      <Badge variant={getOutcomeBadgeVariant(detail.outcome)}>
        {getOutcomeLabel(detail.outcome)}
      </Badge>
      <span>{getPersonName(detail)}</span>
      <span>·</span>
      <span>{formatDate(detail.timestamp, true)}</span>
      {detail.exitCode !== null && detail.exitCode !== undefined && (
        <>
          <span>·</span>
          <span>exit {detail.exitCode}</span>
        </>
      )}
      <span>·</span>
      <span>{formatDurationMs(detail.durationMs)}</span>
    </div>

    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 rounded-md border border-line bg-surface p-3 text-body-sm">
      <dt className="text-muted-foreground">{detail.jobId ? "Source" : "Conversation"}</dt>
      <dd className="min-w-0 truncate">{getSourceLabel(detail)}</dd>
      {detail.jobId && (
        <>
          <dt className="text-muted-foreground">Run id</dt>
          <dd className="min-w-0 break-all font-mono text-[12px]">{detail.jobId}</dd>
        </>
      )}
      <dt className="text-muted-foreground">Sandbox id</dt>
      <dd className="min-w-0 truncate font-mono text-[12px]">{detail.sandboxId || "—"}</dd>
      <dt className="text-muted-foreground">Stored code SHA-256</dt>
      <dd className="min-w-0 break-all font-mono text-[12px]">{detail.codeSha256}</dd>
      {detail.inputNames.length > 0 && (
        <>
          <dt className="text-muted-foreground">Input names</dt>
          <dd className="min-w-0 break-words">{detail.inputNames.join(", ")}</dd>
        </>
      )}
      {detail.files.length > 0 && (
        <>
          <dt className="text-muted-foreground">Files produced</dt>
          <dd className="min-w-0 break-words">{detail.files.join(", ")}</dd>
        </>
      )}
      {detail.workspaceReset && (
        <>
          <dt className="text-muted-foreground">Workspace</dt>
          <dd>Reset during the run</dd>
        </>
      )}
    </dl>

    {detail.error && (
      <Alert
        variant="destructive"
        icon={WarningCircleIcon}
        title="Run error"
        description={detail.error}
      />
    )}

    <CodeBlock
      title={detail.codeTruncated ? "Code (truncated)" : "Code"}
      code={detail.code || "(empty)"}
    />
  </div>
);
