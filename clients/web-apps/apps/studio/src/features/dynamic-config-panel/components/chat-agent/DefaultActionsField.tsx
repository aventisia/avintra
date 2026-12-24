import { Input } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { type KeyboardEvent, useRef, useState } from "react";
import { useController, useFormContext } from "react-hook-form";

/** Starter suggestions as rows, with an add row beneath. */
export const DefaultActionsField = ({ name }: { name: string }) => {
  const { field } = useController({ name });
  const { formState } = useFormContext();
  const readOnly = formState.disabled || field.disabled;
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  const actions: string[] = Array.isArray(field.value) ? field.value : [];
  const action = draft.trim();
  const isDuplicate = actions.includes(action);
  const canAdd = !readOnly && action !== "" && !isDuplicate;

  const addAction = () => {
    if (readOnly || !canAdd) return;
    field.onChange([...actions, action]);
    setDraft("");
    inputRef.current?.focus();
  };

  const removeAction = (item: string) => {
    if (readOnly) return;
    field.onChange(actions.filter((other) => other !== item));
  };

  const addOnEnter = (event: KeyboardEvent<HTMLInputElement>) => {
    if (readOnly || event.key !== "Enter") return;
    event.preventDefault();
    addAction();
  };

  return (
    <div className="space-y-2">
      <div className="overflow-hidden rounded-md border border-line">
        {actions.length > 0 ? (
          <ul aria-label="Default actions" className="divide-y divide-line">
            {actions.map((item) => (
              <li
                key={item}
                className="flex items-center gap-3 px-3 py-1.5 animate-in fade-in duration-150"
              >
                <span className="min-w-0 flex-1 break-words text-body-sm text-ink">{item}</span>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon6"
                  aria-label={`Remove ${item}`}
                  onClick={() => removeAction(item)}
                  disabled={readOnly}
                  className="text-muted-foreground hover:bg-bad/10 hover:text-bad"
                >
                  <TrashIcon aria-hidden="true" className="size-3.5" />
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="px-3 py-2.5 text-hint text-muted-foreground">
            No actions yet. The chat opens without suggestions.
          </p>
        )}
        <div className="flex items-center gap-2 border-t border-line bg-sunken/50 px-3 py-2">
          <Input
            ref={inputRef}
            fieldSize="sm"
            value={draft}
            onChange={(event) => {
              if (readOnly) return;
              setDraft(event.target.value);
            }}
            onKeyDown={addOnEnter}
            placeholder="Track my order"
            aria-label="New action"
            aria-invalid={isDuplicate}
            disabled={readOnly}
          />
          <Button type="button" variant="outline" size="sm" disabled={!canAdd} onClick={addAction}>
            <PlusIcon aria-hidden="true" className="mr-1 size-3.5" />
            Add
          </Button>
        </div>
      </div>
      {isDuplicate && (
        <p role="alert" className="text-hint text-bad">
          This action is already in the list.
        </p>
      )}
    </div>
  );
};
