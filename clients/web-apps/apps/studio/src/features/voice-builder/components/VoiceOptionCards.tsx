import { IconTile } from "@avplatform/ui/icon-tile";
import {
  OPTION_CARD,
  OPTION_CARD_FOCUS_WITHIN,
  OPTION_CARD_IDLE,
  OPTION_CARD_SELECTED,
  cn,
} from "@avplatform/ui/lib";
import type { Icon } from "@phosphor-icons/react";
import { type ReactNode, useId } from "react";

export type VoiceOption = {
  value: string;
  label: string;
  description: string;
  Icon: Icon;
};

type VoiceOptionCardsProps = {
  legend: ReactNode;
  value: string;
  options: readonly VoiceOption[];
  onChange: (value: string) => void;
  /** Disables choosing another option (read-only history). */
  disabled?: boolean;
  /** Extra content at each card's right, such as a glyph of what the option runs. */
  renderTrailing?: (value: string, isSelected: boolean) => ReactNode;
};

/** A radio group drawn as option cards: a glyph tile, a label, and a one-line description each. */
export const VoiceOptionCards = ({
  legend,
  value,
  options,
  onChange,
  disabled,
  renderTrailing,
}: VoiceOptionCardsProps) => {
  const name = useId();

  return (
    <fieldset className="min-w-0" disabled={disabled}>
      <legend className="mb-2.5">{legend}</legend>
      <div className="grid gap-3 sm:grid-cols-2">
        {options.map(({ value: optionValue, label, description, Icon }) => {
          const isSelected = optionValue === value;
          return (
            <label
              key={optionValue}
              className={cn(
                OPTION_CARD,
                OPTION_CARD_FOCUS_WITHIN,
                "flex cursor-pointer items-center gap-3 p-3",
                isSelected ? OPTION_CARD_SELECTED : OPTION_CARD_IDLE,
                disabled && "cursor-not-allowed opacity-50",
              )}
            >
              <input
                type="radio"
                name={name}
                value={optionValue}
                checked={isSelected}
                disabled={disabled}
                onChange={() => {
                  if (disabled) return;
                  onChange(optionValue);
                }}
                className="sr-only"
              />
              <IconTile
                Icon={Icon}
                className={cn("transition-colors duration-150", isSelected && "text-primary-text")}
              />
              <span className="min-w-0 flex-1">
                <span className="block text-body-sm font-semibold text-ink">{label}</span>
                <span className="block text-hint text-muted-foreground">{description}</span>
              </span>
              {renderTrailing?.(optionValue, isSelected)}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
};
