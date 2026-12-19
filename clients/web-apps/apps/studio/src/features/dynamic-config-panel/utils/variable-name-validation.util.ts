import { reqError, variableRegex } from "@avplatform/ui/utils";

const RESERVED_VARIABLE_NAMES = ["IsSuccess", "Status", "StatusMessage"];

/** Returns the inline error for a Set Variable node's Variable Name, or undefined when valid. */
export const getSetVariableNameError = (name: string): string | undefined => {
  if (!name) return reqError("Variable Name");
  if (!variableRegex.test(name))
    return "Variable Name can contain only letters, numbers, and underscores, and must start with a letter or underscore.";
  if (RESERVED_VARIABLE_NAMES.some((reserved) => reserved.toLowerCase() === name.toLowerCase()))
    return `'${name}' is reserved and cannot be used.`;
  return undefined;
};
