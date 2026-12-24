import {
  BaseFieldProps,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
} from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import { FormFieldSizeType, ISelectOption } from "@avplatform/ui/types";
import { FieldPath, FieldValues, useController, useFormContext } from "react-hook-form";

interface CardSelectFieldProps extends BaseFieldProps {
  name: FieldPath<FieldValues>;
  disabled?: boolean;
  label?: string;
  isRequired?: boolean;
  description?: string;
  size?: FormFieldSizeType;
  selectOptions: ISelectOption[];
}

/** Minimal card-style single selector: title + description per card, no icons. */
export function CardSelectField({
  name,
  label,
  description,
  disabled,
  isRequired,
  size,
  selectOptions,
}: CardSelectFieldProps) {
  const { control } = useFormContext();
  const { field } = useController({ name, control });
  const isDisabled = Boolean(disabled) || field.disabled;

  return (
    <FormField
      control={control}
      name={name}
      render={() => (
        <FormItem className="space-y-0">
          {label && (
            <FormLabelExt
              size={size}
              {...{ label, disabled: isDisabled, isRequired, description }}
            />
          )}
          <div
            role="radiogroup"
            aria-label={label ?? name}
            className="grid grid-cols-2 items-stretch gap-2"
          >
            {selectOptions.map((option) => {
              const selected = field.value === option.value;
              return (
                <button
                  key={option.value}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  disabled={isDisabled}
                  onClick={() => {
                    if (isDisabled) return;
                    field.onChange(option.value);
                  }}
                  className={cn(
                    "flex items-center gap-2.5 rounded-md border px-3 py-2.5 text-left transition-colors",
                    selected ? "border-primary" : "border-border hover:border-muted-foreground/50",
                    isDisabled && "cursor-not-allowed opacity-50",
                  )}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-medium leading-tight">
                      {option.label}
                    </span>
                    {option.description && (
                      <span className="mt-0.5 block text-[11px] leading-snug text-muted-foreground">
                        {option.description}
                      </span>
                    )}
                  </span>
                  <span
                    aria-hidden="true"
                    className={cn(
                      "flex h-4 w-4 shrink-0 items-center justify-center self-center rounded-full border",
                      selected ? "border-primary" : "border-muted-foreground/40",
                    )}
                  >
                    {selected && <span className="h-1.5 w-1.5 rounded-full bg-primary" />}
                  </span>
                </button>
              );
            })}
          </div>
          <FormMessage size={size} />
        </FormItem>
      )}
    />
  );
}
