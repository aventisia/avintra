import { buttonVariants } from "@avplatform/ui/buttons";
import { Dialog, DialogContent, DialogDefaultHeader } from "@avplatform/ui/dialog";
import {
  BaseFieldProps,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
} from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import { CodeIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { FieldPath, FieldValues, useFormContext } from "react-hook-form";

import { CodeEditorField } from "@/components/code-editor/CodeEditorField";

type CodeDialogFieldProps = BaseFieldProps & {
  /** The suffix after the last underscore picks the editor language. */
  name: FieldPath<FieldValues>;
  disabled?: boolean;
  placeholder?: string;
};

/** A "View code" button that opens the field's code in an editor dialog. */
export const CodeDialogField = ({
  name,
  label,
  description,
  isRequired,
  disabled,
  placeholder,
}: CodeDialogFieldProps) => {
  const [isOpen, setIsOpen] = useState(false);
  const { control } = useFormContext<FieldValues>();

  return (
    <>
      <FormField
        control={control}
        name={name}
        render={() => (
          <FormItem size="sm">
            <FormLabelExt size="sm" {...{ label, description, isRequired }} />
            {/* IMPORTANT NOTE: a read-only panel disables every real button, and the code must stay viewable there. */}
            <div
              role="button"
              tabIndex={0}
              className={cn(buttonVariants({ variant: "outline", size: "sm" }), "cursor-pointer")}
              onClick={() => setIsOpen(true)}
              onKeyDown={(event) => {
                if (event.key !== "Enter" && event.key !== " ") return;
                event.preventDefault();
                setIsOpen(true);
              }}
            >
              <CodeIcon className="size-3.5" />
              View code
            </div>
            <FormMessage size="sm" />
          </FormItem>
        )}
      />
      <Dialog open={isOpen} onOpenChange={setIsOpen}>
        <DialogContent data-code-dialog className="!max-w-3xl">
          <DialogDefaultHeader heading={label ?? "Code"} />
          <div className="max-h-[70vh] overflow-auto p-5">
            <CodeEditorField name={name} disabled={disabled} placeholder={placeholder} size="sm" />
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
};
