import { Checkbox } from "@avplatform/ui";
import { Badge } from "@avplatform/ui/badge";
import { HighlightedText } from "@avplatform/ui/highlighted-text";
import { cn } from "@avplatform/ui/lib";
import { Tooltip } from "@avplatform/ui/tooltip";
import { formatCapabilityLabel } from "@avplatform/ui/utils/model-capability.util";

import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";
import { getSupportedModalities } from "../utils/supported-modalities.util";

type ProviderModelRowProps = {
  model: LlmModelInfoDto;
  search: string;
  isEnabled: boolean;
  /** False for an enabled model the provider's catalog no longer returns. */
  isListed: boolean;
  onEnabledChange: (enabled: boolean) => void;
};

/** One model on a provider page: the whole row toggles the model's checkbox. */
export const ProviderModelRow = ({
  model,
  search,
  isEnabled,
  isListed,
  onEnabledChange,
}: ProviderModelRowProps) => {
  const capabilityLabel = formatCapabilityLabel(model.capability);
  const supportedModalities = getSupportedModalities(model);
  const capabilityBadge = capabilityLabel ? (
    <Badge variant="secondary">{capabilityLabel}</Badge>
  ) : null;

  return (
    <li>
      <label className="flex h-row cursor-pointer items-center gap-3 px-3.5 transition-colors hover:bg-hover">
        <Checkbox
          aria-label={`Enable ${model.id}`}
          checked={isEnabled}
          onCheckedChange={(checked) => onEnabledChange(checked === true)}
        />
        <span
          className={cn(
            "min-w-0 truncate text-[13px]",
            isEnabled ? "font-medium text-ink" : "text-ink-2",
          )}
        >
          <HighlightedText text={model.id} query={search.trim()} />
        </span>
        <span className="ml-auto flex shrink-0 items-center gap-1.5">
          {!isListed && (
            <Tooltip content="The provider no longer lists this model. Clear it to stop using it.">
              <span className="inline-flex">
                <Badge variant="draft">Not listed</Badge>
              </span>
            </Tooltip>
          )}
          {supportedModalities && capabilityBadge ? (
            <Tooltip content={`Supported modalities: ${supportedModalities.join(", ")}`}>
              <span className="inline-flex">{capabilityBadge}</span>
            </Tooltip>
          ) : (
            capabilityBadge
          )}
        </span>
      </label>
    </li>
  );
};
