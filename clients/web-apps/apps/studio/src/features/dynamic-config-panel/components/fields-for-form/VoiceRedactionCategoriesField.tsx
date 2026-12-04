import { Input } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import {
  BaseFieldProps,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
} from "@avplatform/ui/form";
import { FormFieldSizeType } from "@avplatform/ui/types";
import { PencilSimpleIcon, PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { useFormContext, useWatch } from "react-hook-form";

import {
  MAX_REDACTION_CATEGORIES,
  MAX_REDACTION_NAME_LENGTH,
  VoiceRedactionCategory,
  normalizeRedactionCategories,
  redactionMarker,
  validateRedactionCategories,
  validateRedactionCategory,
} from "@/utils/voice-redaction/voice-redaction.util";

type VoiceRedactionCategoriesFieldProps = BaseFieldProps & {
  name?: string;
  disabled?: boolean;
  size?: FormFieldSizeType;
};

/** Edits the Voice Agent PII redaction categories as name-only entries. */
export const VoiceRedactionCategoriesField = ({
  name = "__RedactionCategories__Voice",
  disabled,
  label,
  description,
  isRequired,
  size = "sm",
}: VoiceRedactionCategoriesFieldProps) => {
  const { control, setValue } = useFormContext();
  const value = useWatch({ control, name });
  const categories = normalizeRedactionCategories(value);
  const [draftName, setDraftName] = useState<string | null>(null);
  const [editingName, setEditingName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const commit = (next: VoiceRedactionCategory[]) => {
    setValue(name, normalizeRedactionCategories(next), {
      shouldDirty: true,
      shouldTouch: true,
      shouldValidate: true,
    });
  };

  const startAdd = () => {
    setEditingName(null);
    setDraftName("");
    setError(null);
  };

  const startEdit = (category: VoiceRedactionCategory) => {
    setEditingName(category.name);
    setDraftName(category.name);
    setError(null);
  };

  const cancel = () => {
    setDraftName(null);
    setEditingName(null);
    setError(null);
  };

  const updateDraft = (next: string) => {
    setDraftName(next);
    setError(null);
  };

  const save = () => {
    if (draftName === null) return;
    const category = { name: draftName.trim() };
    const others = categories.filter((item) => item.name !== editingName);
    const validation = validateRedactionCategory(category, others);
    if (validation) {
      setError(validation);
      return;
    }

    const next =
      editingName === null
        ? [...categories, category]
        : categories.map((item) => (item.name === editingName ? category : item));
    const listError = validateRedactionCategories(next);
    if (listError) {
      setError(listError);
      return;
    }
    commit(next);
    cancel();
  };

  const remove = (category: VoiceRedactionCategory) => {
    commit(categories.filter((item) => item.name !== category.name));
    if (editingName === category.name) cancel();
  };

  return (
    <FormField
      control={control}
      name={name}
      render={() => (
        <FormItem className="space-y-2">
          {label && <FormLabelExt size={size} {...{ label, disabled, isRequired, description }} />}

          <div className="space-y-2">
            {categories.map((category) => {
              const isEditing = editingName === category.name && draftName !== null;
              if (isEditing) {
                return (
                  <div
                    key={category.name.toLowerCase()}
                    className="space-y-2 rounded-md border border-line bg-sunken/30 p-3"
                  >
                    <Input
                      value={draftName ?? ""}
                      onChange={(event) => updateDraft(event.target.value)}
                      placeholder="e.g. Employee ID"
                      aria-label="Category name"
                      disabled={disabled}
                      maxLength={MAX_REDACTION_NAME_LENGTH}
                      fieldSize="sm"
                    />
                    {draftName && draftName.trim() && (
                      <p className="text-hint text-muted-foreground">
                        Redaction label{" "}
                        <span className="font-mono text-ink-2">{redactionMarker(draftName)}</span>
                      </p>
                    )}
                    <div className="flex justify-end gap-2">
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={cancel}
                        disabled={disabled}
                      >
                        Cancel
                      </Button>
                      <Button type="button" size="sm" onClick={save} disabled={disabled}>
                        Save category
                      </Button>
                    </div>
                  </div>
                );
              }

              return (
                <div
                  key={category.name.toLowerCase()}
                  className="rounded-md border border-line px-3 py-2"
                >
                  <div className="flex items-center gap-2">
                    <div className="min-w-0 flex-1 space-y-0.5">
                      <p className="truncate text-body-sm font-medium text-ink">{category.name}</p>
                      <p className="truncate font-mono text-label text-muted-foreground">
                        {redactionMarker(category.name)}
                      </p>
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon6"
                      onClick={() => startEdit(category)}
                      disabled={disabled}
                      aria-label={`Edit ${category.name}`}
                    >
                      <PencilSimpleIcon aria-hidden="true" className="size-3.5" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon6"
                      onClick={() => remove(category)}
                      disabled={disabled}
                      aria-label={`Remove ${category.name}`}
                      className="text-muted-foreground hover:bg-bad/10 hover:text-bad"
                    >
                      <TrashIcon aria-hidden="true" className="size-3.5" />
                    </Button>
                  </div>
                </div>
              );
            })}

            {draftName !== null && editingName === null && (
              <div className="space-y-2 rounded-md border border-line bg-sunken/30 p-3">
                <Input
                  value={draftName}
                  onChange={(event) => updateDraft(event.target.value)}
                  placeholder="e.g. Employee ID"
                  aria-label="Category name"
                  disabled={disabled}
                  maxLength={MAX_REDACTION_NAME_LENGTH}
                  fieldSize="sm"
                />
                {draftName.trim() && (
                  <p className="text-hint text-muted-foreground">
                    Redaction label{" "}
                    <span className="font-mono text-ink-2">{redactionMarker(draftName)}</span>
                  </p>
                )}
                <div className="flex justify-end gap-2">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={cancel}
                    disabled={disabled}
                  >
                    Cancel
                  </Button>
                  <Button type="button" size="sm" onClick={save} disabled={disabled}>
                    Add category
                  </Button>
                </div>
              </div>
            )}

            {error && (
              <p role="alert" className="text-hint text-bad">
                {error}
              </p>
            )}

            {draftName === null && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={startAdd}
                disabled={disabled || categories.length >= MAX_REDACTION_CATEGORIES}
              >
                <PlusIcon aria-hidden="true" className="mr-1 size-3.5" />
                Add category
              </Button>
            )}
          </div>

          <FormMessage size={size} />
        </FormItem>
      )}
    />
  );
};
