import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import { ArrowsLeftRightIcon } from "@phosphor-icons/react";
import { useController } from "react-hook-form";

import { ConfigFieldCard } from "@/features/dynamic-config-panel";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import { useManagerAgentOptions } from "../hooks/useManagerAgentOptions.hook";
import { getStaleManagerId } from "../utils/voice-handover.util";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceEscalationCard } from "./VoiceEscalationCard";
import { VoiceTabHeading } from "./VoiceTabHeading";

const NO_MANAGER_VALUE = "none";

/** Handover tab: the manager agent and the people this agent can escalate to. */
export const VoiceHandoverSection = () => (
  <VoiceBuilderSection
    id="handover"
    intro={
      <div className="space-y-1">
        <VoiceTabHeading label="Handover" title="Who takes over when the agent cannot help" />
        <p className="text-hint text-muted-foreground">
          Hand a call to another agent, or transfer the caller to a person by phone or SIP.
        </p>
      </div>
    }
  >
    <ConfigFieldCard
      Icon={ArrowsLeftRightIcon}
      tone="sky"
      label="Hands over"
      title="Manager agent"
      description="Only published Voice agents can be picked. Delegation is limited to two levels."
    >
      <ManagerAgentPicker />
    </ConfigFieldCard>
    <VoiceEscalationCard />
  </VoiceBuilderSection>
);

const ManagerAgentPicker = () => {
  const { field } = useController({ name: VOICE_FIELDS.managerAgent });
  const { options, isLoading, isError } = useManagerAgentOptions();
  const staleManagerId =
    !isLoading && !isError ? getStaleManagerId(options, field.value, NO_MANAGER_VALUE) : null;

  return (
    <div className="space-y-2">
      <Select
        value={field.value || NO_MANAGER_VALUE}
        onValueChange={(value) => field.onChange(value === NO_MANAGER_VALUE ? "" : value)}
      >
        <SelectTrigger aria-label="Manager agent" ref={field.ref} size="base">
          <SelectValue placeholder="No manager" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={NO_MANAGER_VALUE}>No manager</SelectItem>
          {options.map(({ id, name }) => (
            <SelectItem key={id} value={id}>
              {name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      {staleManagerId && (
        <p role="alert" className="text-hint text-bad">
          The selected manager is no longer a published Voice agent.{" "}
          <button type="button" className="underline" onClick={() => field.onChange("")}>
            Clear it
          </button>{" "}
          or pick another manager.
        </p>
      )}

      <ManagerAgentStatus
        isLoading={isLoading}
        isError={isError}
        isEmpty={!isLoading && !isError && options.length === 0}
      />
    </div>
  );
};

type ManagerAgentStatusProps = {
  isLoading: boolean;
  isError: boolean;
  isEmpty: boolean;
};

const ManagerAgentStatus = ({ isLoading, isError, isEmpty }: ManagerAgentStatusProps) => {
  if (isError) {
    return (
      <p role="alert" className="text-hint text-bad">
        Manager agents could not be loaded. Try again later.
      </p>
    );
  }

  if (isLoading) {
    return <p className="text-hint text-muted-foreground">Loading manager agents…</p>;
  }

  if (isEmpty) {
    return (
      <p className="text-hint text-muted-foreground">
        No published Voice agents yet. Publish one to offer it as a manager.
      </p>
    );
  }

  return null;
};
