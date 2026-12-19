import { useEffect } from "react";
import { FieldValues, UseFormReturn } from "react-hook-form";

import { getNodeConfigValidator } from "../utils/node-config-validation.util";

/**
 * Applies the node-specific cross-field validation rules to the config form.
 */
export const useNodeConfigValidation = (
  form: UseFormReturn<FieldValues>,
  nodeUniqueName: string,
) => {
  useEffect(() => {
    const validate = getNodeConfigValidator(nodeUniqueName);
    if (!validate) return;

    validate(form);

    const subscription = form.watch(() => validate(form));
    return () => subscription.unsubscribe();
  }, [form, nodeUniqueName]);
};
