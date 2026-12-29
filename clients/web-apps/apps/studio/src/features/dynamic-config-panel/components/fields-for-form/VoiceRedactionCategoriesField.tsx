import { TagInput } from "@avplatform/ui";
import {
  BaseFieldProps,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
} from "@avplatform/ui/form";
import { FormFieldSizeType } from "@avplatform/ui/types";
import { useFormContext, useWatch } from "react-hook-form";

import { MAX_REDACTION_NAME_LENGTH } from "@/utils/voice-redaction/voice-redaction.util";

type VoiceRedactionCategoriesFieldProps = BaseFieldProps & {
  name?: string;
  disabled?: boolean;
  size?: FormFieldSizeType;
};

/** Edits the Voice Agent PII redaction categories as tags; Enter or comma adds one. */
export const VoiceRedactionCategoriesField = ({
  name = "__RedactionCategories__Voice",
  disabled,
  label,
  description,
  isRequired,
  size = "sm",
}: VoiceRedactionCategoriesFieldProps) => {
  const { control, setValue, formState } = useFormContext();
  const isDisabled = Boolean(disabled) || formState.disabled;
  const value = useWatch({ control, name });
  const names: string[] = Array.isArray(value)
    ? value.flatMap((category) => (typeof category?.name === "string" ? [category.name] : []))
    : [];

  const updateNames = (next: string[]) => {
    if (isDisabled) return;
    const categories = next.map((tag) => ({ name: tag.trim() })).filter((tag) => tag.name);
    setValue(name, categories, { shouldDirty: true, shouldTouch: true, shouldValidate: true });
  };

  return (
    <FormField
      control={control}
      name={name}
      render={() => (
        <FormItem className="space-y-2">
          {label && (
            <FormLabelExt
              size={size}
              {...{ label, disabled: isDisabled, isRequired, description }}
            />
          )}

          <TagInput
            value={names}
            onChange={(next) => updateNames(typeof next === "function" ? next(names) : next)}
            separators={[","]}
            placeholder="Type a category and press Enter, e.g. Employee ID"
            maxLength={MAX_REDACTION_NAME_LENGTH}
            disabled={isDisabled}
            fieldSize={size}
          />

          <FormMessage size={size} />
        </FormItem>
      )}
    />
  );
};
