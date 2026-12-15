import { StopPropagationWrapper } from "@avplatform/ui";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
import { Tooltip } from "@avplatform/ui/tooltip";
import { ChatCircleIcon, PhoneCallIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import {
  ExecutionAction,
  getAgentStatusLabel,
  isAgentRunning,
} from "@/features/04-assist/my-agents";
import { VoiceCallDialog } from "@/features/04-assist/voice/components/VoiceCallDialog";

import { AgentRun } from "../../types/agent-row.type";

const CHAT_VOICE_ACTIONS = {
  chat: { label: "Open chat", Icon: ChatCircleIcon },
  voice: { label: "Start call", Icon: PhoneCallIcon },
} as const;

type AgentRunControlProps = {
  run: AgentRun;
  flowName: string;
};

/**
 * Run action of a row assigned to the user: Execute/Abort for an automation agent, a link into the
 * chat experience for a shared chat agent, or the call dialog for a shared voice agent.
 */
export const AgentRunControl = ({ run, flowName }: AgentRunControlProps) => {
  const navigate = useNavigate();
  const [isCallOpen, setIsCallOpen] = useState(false);

  if (run.kind === "automation") {
    return (
      <ExecutionAction
        executionState={run.status ?? "Offline"}
        rowId={run.versionId}
        flowName={flowName}
        flowVersionNumber={run.versionNumber}
        supportedPlatform={run.supportedPlatform}
        jobId={run.jobId}
      />
    );
  }

  const { label, Icon } = CHAT_VOICE_ACTIONS[run.kind];

  const isVoice = run.kind === "voice";

  return (
    <>
      <Tooltip content={label}>
        <Button
          variant="ghost"
          size="icon8"
          className="hover:bg-hover"
          aria-label={label}
          onClick={() => (isVoice ? setIsCallOpen(true) : navigate(`/?agent=${run.versionId}`))}
        >
          <Icon className="h-[1.125rem] w-[1.125rem] text-ink-2" />
        </Button>
      </Tooltip>
      {isVoice && isCallOpen && (
        <StopPropagationWrapper>
          <VoiceCallDialog
            flowVersionId={run.versionId}
            agentName={flowName}
            versionNumber={run.versionNumber}
            languageModel={run.languageModel}
            onClose={() => setIsCallOpen(false)}
          />
        </StopPropagationWrapper>
      )}
    </>
  );
};

/** Live machine status of an assigned automation agent. */
export const AgentStatusBadge = ({ status }: { status?: string }) => {
  if (!status) return <span className="text-muted-foreground">-</span>;

  return (
    <Badge variant={isAgentRunning({ status }) ? "running" : "queued"}>
      {getAgentStatusLabel({ status })}
    </Badge>
  );
};
