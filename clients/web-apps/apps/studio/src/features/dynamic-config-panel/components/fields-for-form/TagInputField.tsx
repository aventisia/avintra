import { TagInput } from "@avplatform/ui";
import {
  BaseFieldProps,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
} from "@avplatform/ui/form";
import { FormFieldSizeType } from "@avplatform/ui/types";
import { FieldPath, FieldValues, useController, useFormContext } from "react-hook-form";

import { VariableSelectorWrapper } from "@/components/variable-selector/VariableSelectorWrapper";

import { useVariableInsertion } from "../../hooks/useVariableInsertion.hook";
import { VariablesTrigger } from "./VariablesTrigger";

const FIELDS_WITH_SPACED_VALUES = /^(categories|order_?by)$/i;

interface TagInputFieldProps extends BaseFieldProps {
  name: FieldPath<FieldValues>;
  disabled?: boolean;
  label?: string;
  isRequired?: boolean;
  description?: string;
  size?: FormFieldSizeType;
  placeholder?: string;
}

/** Tag-style string-array field with variable-picker support and no add button. */
export function TagInputField({
  name,
  label,
  placeholder,
  description,
  disabled,
  isRequired,
  size,
}: TagInputFieldProps) {
  const { control } = useFormContext();
  const { field } = useController({ name, control });
  const isDisabled = Boolean(disabled) || field.disabled;

  const items: string[] = Array.isArray(field.value) ? field.value : [];

  useVariableInsertion(
    name,
    (token) => {
      if (isDisabled) return;
      if (!items.includes(token)) field.onChange([...items, token]);
    },
    !isDisabled,
  );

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
          <VariableSelectorWrapper inputUniqueName={name}>
            <div className="group relative">
              {!isDisabled && (
                <VariablesTrigger name={name} className={label ? "top-0" : "-top-5"} />
              )}
              <TagInput
                value={items}
                onChange={(next) => {
                  if (isDisabled) return;
                  field.onChange(typeof next === "function" ? next(items) : next);
                }}
                placeholder={placeholder}
                disabled={isDisabled}
                fieldSize={size}
                separators={FIELDS_WITH_SPACED_VALUES.test(name) ? [","] : undefined}
              />
            </div>
          </VariableSelectorWrapper>
          <FormMessage size={size} />
        </FormItem>
      )}
    />
  );
}
