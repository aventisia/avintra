import { CaretDownIcon, CheckIcon, PlusIcon } from "@phosphor-icons/react";
import * as React from "react";

import { LoadingSpinner } from "@/ui/components/LoadingSpinner";
import { Button } from "@/ui/components/buttons";
import {
  Command,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/ui/components/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/ui/components/popover";
import { cn } from "@/ui/lib";
import { type FormFieldSizeType } from "@/ui/types";

import { type CredentialPickerOption, filterCredentialOptions } from "./credential-picker.util";

type CredentialPickerProps = {
  id?: string;
  value?: string;
  onValueChange: (value: string) => void;
  options: CredentialPickerOption[];
  /** Opens the credential create flow. The row is hidden when omitted. */
  onCreate?: () => void;
  /** Refetches the list when the picker opens and when the window regains focus. */
  onRefresh?: () => void;
  isLoading?: boolean;
  disabled?: boolean;
  placeholder?: string;
  searchPlaceholder?: string;
  /** Shown when there are no options to pick from. */
  emptyMessage?: string;
  size?: FormFieldSizeType;
  className?: string;
  ariaLabel?: string;
  optionIcon?: React.ReactNode | ((option: CredentialPickerOption) => React.ReactNode);
  triggerRef?: React.Ref<HTMLButtonElement>;
};

const sizeClasses: Record<FormFieldSizeType, string> = {
  xs: "h-6 px-2 text-2xs",
  sm: "h-7 px-2.5 text-xs",
  base: "h-8 px-3 text-body",
};

/**
 * Searchable credential picker with an optional pinned create action.
 *
 * Keyboard handling (arrows, Enter, Esc) comes from the shared `Command` primitives.
 */
export const CredentialPicker = ({
  id,
  value,
  onValueChange,
  options,
  onCreate,
  onRefresh,
  isLoading,
  disabled,
  placeholder = "Select credential",
  searchPlaceholder = "Search credentials",
  emptyMessage = "No credentials yet",
  size = "sm",
  className,
  ariaLabel,
  optionIcon,
  triggerRef,
}: CredentialPickerProps) => {
  const [open, setOpen] = React.useState(false);
  const [search, setSearch] = React.useState("");
  const selectedOption = options.find((option) => option.value === value);
  const selectedItemRef = React.useRef<HTMLDivElement>(null);
  const iconFor = (option: CredentialPickerOption) =>
    typeof optionIcon === "function" ? optionIcon(option) : optionIcon;

  const visibleOptions = React.useMemo(
    () => filterCredentialOptions(options, search),
    [options, search],
  );

  React.useEffect(() => {
    if (open) onRefresh?.();
  }, [open, onRefresh]);

  React.useEffect(() => {
    if (!open) setSearch("");
  }, [open]);

  React.useEffect(() => {
    if (!open || !onRefresh) return;

    const handleFocus = () => onRefresh();
    window.addEventListener("focus", handleFocus);
    return () => window.removeEventListener("focus", handleFocus);
  }, [open, onRefresh]);

  React.useEffect(() => {
    if (!open) return;

    const timer = window.setTimeout(() => {
      selectedItemRef.current?.scrollIntoView({ block: "nearest" });
    }, 100);
    return () => window.clearTimeout(timer);
  }, [open]);

  const isListEmpty = !isLoading && options.length === 0;
  const hasNoMatches = options.length > 0 && visibleOptions.length === 0;

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          ref={triggerRef}
          id={id}
          type="button"
          variant="field"
          role="combobox"
          disabled={disabled}
          aria-label={ariaLabel}
          aria-expanded={open}
          className={cn("w-full justify-between font-normal", sizeClasses[size], className)}
        >
          <span className="flex min-w-0 items-center gap-2">
            {selectedOption && iconFor(selectedOption)}
            <span className={cn("truncate", selectedOption ? "text-ink" : "text-muted-foreground")}>
              {selectedOption?.label ?? placeholder}
            </span>
          </span>
          <CaretDownIcon className="ml-2 size-4 shrink-0 opacity-50" />
        </Button>
      </PopoverTrigger>

      <PopoverContent align="start" className="w-[--radix-popover-trigger-width] min-w-64 p-1.5">
        <Command shouldFilter={false}>
          <div className="mb-1 rounded-md bg-sunken">
            <CommandInput
              className="h-9 text-xs"
              placeholder={searchPlaceholder}
              value={search}
              onValueChange={setSearch}
              autoFocus
            />
          </div>

          <CommandList className="max-h-64">
            <CommandGroup>
              {isLoading && options.length === 0 ? (
                <div className="flex h-20 items-center justify-center gap-2 p-4 text-xs text-muted-foreground">
                  <LoadingSpinner className="size-3.5 text-primary" />
                  Fetching credentials...
                </div>
              ) : null}

              {isListEmpty ? (
                <p className="px-2 py-6 text-center text-xs text-muted-foreground">
                  {emptyMessage}
                </p>
              ) : null}

              {hasNoMatches ? (
                <p className="px-2 py-6 text-center text-xs text-muted-foreground">
                  No matching credentials.
                </p>
              ) : null}

              {visibleOptions.map((option) => {
                const isSelected = option.value === value;
                return (
                  <CommandItem
                    key={option.value}
                    value={`${option.label} ${option.value}`}
                    ref={isSelected ? selectedItemRef : null}
                    disabled={option.disabled}
                    onSelect={() => {
                      onValueChange(option.value);
                      setOpen(false);
                    }}
                    className="gap-2.5 py-2"
                  >
                    {iconFor(option)}
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">{option.label}</span>
                      {option.description ? (
                        <span className="block truncate text-[11.5px] leading-4 text-muted-foreground">
                          {option.description}
                        </span>
                      ) : null}
                    </span>
                    <CheckIcon
                      className={cn("size-3.5 shrink-0", isSelected ? "opacity-100" : "opacity-0")}
                    />
                  </CommandItem>
                );
              })}
            </CommandGroup>
          </CommandList>

          {onCreate ? (
            <div className="mt-1 border-t border-line pt-1">
              <CommandItem
                forceMount
                value="__create_credential__"
                onSelect={() => {
                  setOpen(false);
                  onCreate();
                }}
                className="gap-2.5 py-2 text-primary-text"
              >
                <PlusIcon className="size-4 shrink-0" />
                <span className="font-medium">Create credential</span>
              </CommandItem>
            </div>
          ) : null}
        </Command>
      </PopoverContent>
    </Popover>
  );
};

CredentialPicker.displayName = "CredentialPicker";
