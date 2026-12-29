import { AutosizeTextarea } from "@avplatform/ui";
import {
  BaseFieldProps,
  FormControl,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
} from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import * as React from "react";
import { FieldPath, FieldValues, useController, useFormContext } from "react-hook-form";

import { VariableSelectorWrapper } from "@/components/variable-selector/VariableSelectorWrapper";

import { useVariableInsertion } from "../../hooks/useVariableInsertion.hook";
import { VariablesTrigger } from "./VariablesTrigger";

interface ConfigPanelAutosizeTextareaFieldProps
  extends React.ComponentPropsWithoutRef<typeof AutosizeTextarea>, BaseFieldProps {
  /** The name of the form field. */
  name: FieldPath<FieldValues>;
  /** Leaves out the Variables popover button, for fields that list their variables elsewhere. */
  hideVariablesTrigger?: boolean;
}

/**
 * A custom autosize textarea form field component with label (if provided)
 */
const ConfigPanelAutosizeTextareaField = ({
  name,
  minHeight,
  maxHeight = 200,
  label,
  isRequired,
  description,
  className,
  disabled,
  hideVariablesTrigger = false,
  ...props
}: ConfigPanelAutosizeTextareaFieldProps) => {
  const caretRef = React.useRef<number>(0);

  // Get the form context
  const { control } = useFormContext<FieldValues>();

  const { field: textareaField } = useController({
    name,
    control,
  });
  const isDisabled = Boolean(disabled) || textareaField.disabled;

  // Set caret position on blur
  const handleCaretChange = (e: React.SyntheticEvent<HTMLTextAreaElement>) => {
    caretRef.current = e.currentTarget.selectionStart ?? 0;
  };

  // Insert the selected variable into the textarea at the caret position
  useVariableInsertion(
    name,
    (token) => {
      if (isDisabled) return;
      const pos = caretRef.current;

      if (textareaField.value === undefined) {
        textareaField.onChange(token);
      } else {
        textareaField.onChange(
          textareaField.value.slice(0, pos) + token + textareaField.value.slice(pos),
        );
      }

      // TODO: Restore focus and move caret after inserted text
      // requestAnimationFrame(() => {
      //   el.focus();
      //   const caretEnd = pos + token.length;
      //   el.setSelectionRange(caretEnd, caretEnd);
      // });
    },
    !isDisabled,
  );

  // Render the AutosizeTextareaField component
  return (
    <VariableSelectorWrapper inputUniqueName={name}>
      <div className="group relative">
        {!hideVariablesTrigger && !isDisabled && (
          <VariablesTrigger name={name} className={label ? "top-0" : "-top-5"} />
        )}
        <FormField
          {...{ name, textareaField }}
          render={({ field }) => (
            <FormItem>
              {label && (
                <FormLabelExt {...{ label, disabled: isDisabled, isRequired, description }} />
              )}

              <FormControl>
                <AutosizeTextarea
                  size="sm"
                  minHeight={minHeight}
                  maxHeight={maxHeight}
                  className={cn("h-8", className)}
                  {...field}
                  disabled={isDisabled}
                  onBlur={(e) => {
                    field.onBlur();
                    handleCaretChange(e);
                  }}
                  ref={field.ref}
                  {...props}
                />
              </FormControl>

              <FormMessage />
            </FormItem>
          )}
        />
      </div>
    </VariableSelectorWrapper>
  );
};

ConfigPanelAutosizeTextareaField.displayName = "ConfigPanelAutosizeTextareaField";

export { ConfigPanelAutosizeTextareaField, type ConfigPanelAutosizeTextareaFieldProps };
