import { LoadingSpinner } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { CrudDialogActions } from "@avplatform/ui/crud-dialog";
import { Form } from "@avplatform/ui/form";
import { MagnifyingGlassIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { z } from "zod";

import { RenderField, shouldRenderField, useDefineDCPForm } from "..";

export const DCPForm = () => {
  const [showOuputFields, setShowOutputFields] = useState(false);

  // Define form
  const {
    form,
    watch,
    nodeConfig,
    isFormReady,
    // eslint-disable-next-line @typescript-eslint/no-unused-vars
    nodeConfigZodSchema,
    // nodeId,
    // nodeUniqueName,
    inputKeys,
    outputKeys,
    // nodeLabel,
    setShowDialog,
    isLoading,
  } = useDefineDCPForm();

  // Watch all form values
  const watchedValues = watch();

  // Check if output fields should be shown based on node configuration and watched values
  useEffect(() => {
    const renderedOutputFields = nodeConfig.filter((field) =>
      shouldRenderField("Output", field, watchedValues),
    );

    setShowOutputFields(renderedOutputFields.map((field) => field.name).length > 0);
  }, [isFormReady, nodeConfig, watchedValues]);

  // Define submit handler
  const onSubmit = (formData: z.infer<typeof nodeConfigZodSchema>) => {
    console.log(formData);

    // Close the dialog
    setShowDialog(false);
  };

  // Return the form
  return (
    <>
      {isLoading ? (
        <div className="flex items-center justify-center gap-2 py-12 text-[13px] text-muted-foreground">
          <LoadingSpinner className="h-5 w-5 text-primary" />
        </div>
      ) : !isFormReady ? (
        <div className="flex items-center justify-center gap-2 py-12 text-[13px] text-muted-foreground">
          <MagnifyingGlassIcon className="text-icon h-5 w-5" />
          Configuration not found for this node.
        </div>
      ) : (
        <Form
          methods={form}
          onSubmit={(e) => {
            e.preventDefault();
            onSubmit(form.getValues());
          }}
          // disabled={isPublished}
        >
          {/* Input fields */}
          <div className="mt-1 space-y-3.5">
            {nodeConfig.map((field) => {
              // Check if the field should be rendered based on direction and renderIf conditions
              if (!shouldRenderField("Input", field, watchedValues)) {
                //Remove the key from inputKeys if the field is not rendered
                if (inputKeys.includes(field.name))
                  inputKeys.splice(inputKeys.indexOf(field.name), 1);
                return null;
              }

              // Add the field name to inputKeys if not already present
              if (!inputKeys.includes(field.name)) inputKeys.push(field.name);

              // Render the field
              return <RenderField key={field.name} {...field} />;
            })}
          </div>

          {/* Output fields */}
          {showOuputFields ? (
            <>
              <h3 className="!mt-6 flex items-center gap-1 text-sm font-medium">
                <span className="font-mono text-label uppercase text-muted-foreground">
                  Outputs
                </span>
                <span className="h-px flex-grow bg-line"></span>
              </h3>

              <div className="space-y-3 rounded-lg border bg-sunken px-3.5 py-3">
                {nodeConfig.map((field) => {
                  // Check if the field should be rendered based on direction and renderIf conditions
                  if (!shouldRenderField("Output", field, watchedValues)) {
                    //Remove the key from outputKeys if the field is not rendered
                    if (outputKeys.includes(field.name))
                      outputKeys.splice(outputKeys.indexOf(field.name), 1);
                    return null;
                  }

                  // Add the field name to outputKeys if not already present
                  if (!outputKeys.includes(field.name)) outputKeys.push(field.name);

                  return <RenderField key={field.name} {...field} />;
                })}
              </div>
            </>
          ) : null}

          <CrudDialogActions>
            <Button type="submit" className="min-w-[5rem]">
              Save changes
            </Button>
          </CrudDialogActions>
        </Form>
      )}
    </>
  );
};
