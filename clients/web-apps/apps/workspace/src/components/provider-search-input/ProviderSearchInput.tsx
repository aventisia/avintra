import { Input } from "@avplatform/ui";
import { MagnifyingGlassIcon, XIcon } from "@phosphor-icons/react";
import { useRef } from "react";

type ProviderSearchInputProps = {
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  label: string;
};

/** Toolbar search box with a clear button; Escape clears it. */
export const ProviderSearchInput = ({
  value,
  onChange,
  placeholder,
  label,
}: ProviderSearchInputProps) => {
  const inputRef = useRef<HTMLInputElement>(null);

  const clear = () => {
    onChange("");
    inputRef.current?.focus();
  };

  return (
    <div className="relative w-full sm:w-72">
      <MagnifyingGlassIcon
        aria-hidden="true"
        className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
      />
      <Input
        ref={inputRef}
        type="search"
        aria-label={label}
        placeholder={placeholder}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Escape" || !value) return;
          event.stopPropagation();
          onChange("");
        }}
        className="h-8 rounded-md pl-8 pr-8 text-sm [&::-webkit-search-cancel-button]:hidden"
      />
      {value && (
        <button
          type="button"
          aria-label="Clear search"
          onClick={clear}
          className="absolute right-1.5 top-1/2 grid size-5 -translate-y-1/2 place-items-center rounded-md text-muted-foreground outline-none transition-colors hover:bg-hover hover:text-ink-2 focus-visible:shadow-focus"
        >
          <XIcon className="size-3.5" />
        </button>
      )}
    </div>
  );
};
