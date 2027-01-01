import { Button } from "@avplatform/ui/buttons";
import {
  BaseFieldProps,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
  InputField,
} from "@avplatform/ui/form";
import { PlusIcon, XIcon } from "@phosphor-icons/react";
import { FieldPath, FieldValues, useFieldArray, useFormContext } from "react-hook-form";

import { ConfigPanelAutosizeTextareaField } from "./ConfigPanelAutosizeTextareaField";

type NameValueListFieldProps = BaseFieldProps & {
  name: FieldPath<FieldValues>;
  disabled?: boolean;
};

/** Edits rows of a name and a value; each value can insert variables from earlier steps. */
export const NameValueListField = ({
  name,
  label,
  description,
  disabled,
}: NameValueListFieldProps) => {
  const { control, formState } = useFormContext<FieldValues>();
  const { fields, append, remove } = useFieldArray({ control, name });
  const isDisabled = Boolean(disabled) || formState.disabled;

  return (
    <FormField
      control={control}
      name={name}
      render={() => (
        <FormItem size="sm">
          {label && (
            <FormLabelExt size="sm" label={label} description={description} disabled={isDisabled} />
          )}
          <div className="space-y-1.5">
            {fields.map((row, index) => (
              <div key={row.id} className="flex items-start gap-1.5">
                <div className="w-32 shrink-0">
                  <InputField
                    name={`${name}.${index}.name`}
                    aria-label={`Input ${index + 1} name`}
                    placeholder="name"
                    fieldSize="sm"
                    disabled={isDisabled}
                  />
                </div>
                <div className="min-w-0 flex-1">
                  <ConfigPanelAutosizeTextareaField
                    name={`${name}.${index}.value`}
                    aria-label={`Input ${index + 1} value`}
                    placeholder="Value or variable"
                    minHeight={0}
                    disabled={isDisabled}
                  />
                </div>
                <Button
                  type="button"
                  variant="caution"
                  size="icon7"
                  aria-label={`Remove input ${index + 1}`}
                  onClick={() => remove(index)}
                  disabled={isDisabled}
                >
                  <XIcon className="size-3.5" />
                </Button>
              </div>
            ))}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => append({ name: "", value: "" })}
              disabled={isDisabled}
            >
              <PlusIcon className="size-3.5" />
              Add input
            </Button>
          </div>
          <FormMessage size="sm" />
        </FormItem>
      )}
    />
  );
};
