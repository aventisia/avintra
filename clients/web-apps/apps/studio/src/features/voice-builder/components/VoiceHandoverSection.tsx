import { AsyncSingleSelect } from "@avplatform/ui/async-select";
import { Button } from "@avplatform/ui/buttons";
import { ArrowsLeftRightIcon, XIcon } from "@phosphor-icons/react";
import { useController } from "react-hook-form";

import { ConfigFieldCard, ConfigFieldCount } from "@/features/dynamic-config-panel";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import { useManagerAgentOptions } from "../hooks/useManagerAgentOptions.hook";
import {
  MAX_MANAGER_TARGETS,
  type ManagerAgentOption,
  addManagerTarget,
  getManagerAgentLabel,
  getManagerAgentName,
  getManagerAgentOptionLabel,
  normalizeManagerTargets,
  removeManagerTarget,
  replaceManagerTarget,
} from "../utils/voice-handover.util";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceEscalationCard } from "./VoiceEscalationCard";
import { VoiceTabHeading } from "./VoiceTabHeading";

/** Handover tab: the manager agents and the people this agent can escalate to. */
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
    <ManagerAgentsCard />
    <div className="space-y-1">
      <p className="text-hint text-muted-foreground">
        Each manager answers with its own persona, tools, knowledge, skills, memory, variables, and
        pronunciations. A manager without its own engine, model, or voice inherits this
        agent&apos;s.
      </p>
      <p className="text-hint text-muted-foreground">
        Publish a manager with an engine or voice configured to avoid an incomplete handover.
      </p>
    </div>
    <VoiceEscalationCard />
  </VoiceBuilderSection>
);

const ManagerAgentsCard = () => {
  const { field } = useController({ name: VOICE_FIELDS.managerAgents });
  const { field: legacyField } = useController({ name: VOICE_FIELDS.managerAgent });
  const targets = normalizeManagerTargets(field.value, legacyField.value);

  // IMPORTANT NOTE: the legacy key is updated with the array so clearing the last
  // manager cannot re-read the old value on the next save.
  const updateTargets = (next: string[]) => {
    field.onChange(next);
    legacyField.onChange(next[0] ?? "");
  };

  return (
    <ConfigFieldCard
      Icon={ArrowsLeftRightIcon}
      tone="sky"
      label="Hands over"
      title="Manager agents"
      description="Published and unpublished Voice agents can be picked. Unpublished managers are marked and warned about when publishing."
      aside={
        <ConfigFieldCount
          count={targets.length}
          noun="managers"
          max={MAX_MANAGER_TARGETS}
          ariaLabel={`${targets.length} of ${MAX_MANAGER_TARGETS} manager agents selected`}
        />
      }
    >
      <ManagerAgentPicker targets={targets} onChange={updateTargets} />
    </ConfigFieldCard>
  );
};

type ManagerAgentPickerProps = {
  targets: string[];
  onChange: (targets: string[]) => void;
};

const ManagerAgentPicker = ({ targets, onChange }: ManagerAgentPickerProps) => {
  const { options, staleManagerIds, isError, isLoading, searchOptions } =
    useManagerAgentOptions(targets);
  const atLimit = targets.length >= MAX_MANAGER_TARGETS;

  return (
    <div className="space-y-2">
      {targets.length > 0 ? (
        <ul className="space-y-1">
          {targets.map((id, index) => {
            const name = getManagerAgentName(options, id);
            const label = getManagerAgentLabel(options, id);
            const isStale = staleManagerIds.includes(id);
            const isPublished = options.find((option) => option.id === id)?.isPublished ?? true;
            const selectedItem = {
              id,
              name: isStale ? `${name} (unavailable)` : name,
              isPublished,
            };
            return (
              <li
                key={id}
                className="flex items-center justify-between gap-2 rounded-md border px-2 py-1"
              >
                <AsyncSingleSelect<ManagerAgentOption, string>
                  queryKeyBase={["manager-agent-row-search", id]}
                  fetcher={searchOptions}
                  filters={targets.filter((target) => target !== id).join("|")}
                  selectedItem={selectedItem}
                  onSelect={(option) => {
                    if (!option) {
                      onChange(removeManagerTarget(targets, id));
                      return;
                    }
                    if (option.id !== id) {
                      onChange(replaceManagerTarget(targets, index, option.id));
                    }
                  }}
                  getItemId={(option) => option.id}
                  getItemLabel={(option) => getManagerAgentOptionLabel(option)}
                  placeholder={`Change ${label}`}
                  size="sm"
                  className="min-w-0 flex-1"
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon6"
                  aria-label={`Remove ${label}`}
                  onClick={() => onChange(removeManagerTarget(targets, id))}
                >
                  <XIcon />
                </Button>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-hint text-muted-foreground">No manager agents selected.</p>
      )}

      <AsyncSingleSelect<ManagerAgentOption, string>
        queryKeyBase={["manager-agent-search"]}
        fetcher={searchOptions}
        filters={targets.join("|")}
        selectedItem={null}
        onSelect={(option) => {
          if (option) onChange(addManagerTarget(targets, option.id));
        }}
        getItemId={(option) => option.id}
        getItemLabel={(option) => getManagerAgentOptionLabel(option)}
        placeholder={atLimit ? `At most ${MAX_MANAGER_TARGETS} managers` : "Search Voice agents"}
        disabled={atLimit}
        size="sm"
      />

      {staleManagerIds.length > 0 && (
        <p role="alert" className="text-hint text-bad">
          Some selected managers are no longer available Voice agents.{" "}
          <button
            type="button"
            className="underline"
            onClick={() => onChange(targets.filter((id) => !staleManagerIds.includes(id)))}
          >
            Clear them
          </button>
          .
        </p>
      )}

      {isLoading && <p className="text-hint text-muted-foreground">Loading manager agents…</p>}

      {isError && (
        <p role="alert" className="text-hint text-bad">
          Manager names could not be loaded. Try again later.
        </p>
      )}
    </div>
  );
};
