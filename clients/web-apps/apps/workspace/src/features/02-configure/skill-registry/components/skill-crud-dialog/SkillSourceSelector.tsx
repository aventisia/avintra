import {
  OPTION_CARD,
  OPTION_CARD_FOCUS,
  OPTION_CARD_IDLE,
  OPTION_CARD_SELECTED,
  cn,
} from "@avplatform/ui/lib";
import { GithubLogoIcon, PencilSimpleLineIcon } from "@phosphor-icons/react";
import { motion } from "motion/react";
import { type KeyboardEvent } from "react";

import { SkillSource } from "../../types/skill-source.type";

type SkillSourceSelectorProps = {
  source: SkillSource;
  onSelect: (source: SkillSource) => void;
};

const SOURCES: { mode: SkillSource; title: string; description: string }[] = [
  {
    mode: "custom",
    title: "Custom",
    description: "Create a skill manually, then add files.",
  },
  {
    mode: "github",
    title: "GitHub",
    description: "Import SKILL.md and files from a public repo.",
  },
];

/**
 * Source selector for the Add skill dialog, styled like the share-access mode cards.
 */
export const SkillSourceSelector = ({ source, onSelect }: SkillSourceSelectorProps) => {
  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    const next: SkillSource = source === "custom" ? "github" : "custom";
    onSelect(next);
  };

  return (
    <div
      role="radiogroup"
      aria-label="Skill source"
      onKeyDown={handleKeyDown}
      className="grid grid-cols-2 gap-3"
    >
      {SOURCES.map(({ mode, title, description }) => {
        const isChecked = source === mode;
        const Icon = mode === "github" ? GithubLogoIcon : PencilSimpleLineIcon;
        return (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={isChecked}
            tabIndex={isChecked ? 0 : -1}
            data-mode={mode}
            onClick={() => onSelect(mode)}
            className={cn(
              OPTION_CARD,
              OPTION_CARD_FOCUS,
              "flex flex-col gap-3 p-4 text-left",
              isChecked ? OPTION_CARD_SELECTED : OPTION_CARD_IDLE,
            )}
          >
            <span className="flex items-center justify-between">
              <span
                className={cn(
                  "grid size-9 place-items-center rounded-md bg-sunken text-ink-2 ring-1 ring-line",
                  isChecked && "text-primary-text",
                )}
              >
                <Icon className="size-[18px]" />
              </span>
              <span
                className={cn(
                  "grid size-[18px] place-items-center rounded-full transition-colors duration-200",
                  isChecked ? "bg-focus" : "bg-surface ring-[1.5px] ring-inset ring-line-field",
                )}
              >
                <motion.span
                  initial={false}
                  animate={{ scale: isChecked ? 1 : 0 }}
                  transition={{ type: "spring", bounce: 0.5, duration: 0.3 }}
                  className="size-1.5 rounded-full bg-popover"
                />
              </span>
            </span>
            <span>
              <span className="block text-[14px] font-semibold text-ink">{title}</span>
              <span className="mt-1 block text-[12.5px] leading-[18px] text-muted-foreground">
                {description}
              </span>
            </span>
          </button>
        );
      })}
    </div>
  );
};
