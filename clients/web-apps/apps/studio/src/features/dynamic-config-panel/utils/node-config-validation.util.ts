import { uuidRegex } from "@avplatform/ui/utils";
import { FieldValues, UseFormReturn } from "react-hook-form";

import { getSetVariableNameError } from "./variable-name-validation.util";

type NodeConfigValidator = (form: UseFormReturn<FieldValues>) => void;

const SET_VARIABLE_NAME_FIELD = "VariableName";

const CREATE_JOB_FIELDS = [
  "TargetFlowVersionId",
  "Machine",
  "JobInputData",
  "ExistingJobId",
  "PollIntervalSeconds",
  "TimeoutSeconds",
];

const isValidJson = (value: string) => {
  try {
    JSON.parse(value);
    return true;
  } catch {
    return false;
  }
};

const validateCreateJobNode: NodeConfigValidator = (form) => {
  const values = form.getValues();
  const targetFlowVersionId = String(values.TargetFlowVersionId ?? "").trim();
  const machine = String(values.Machine ?? "").trim();
  const jobInputData = String(values.JobInputData ?? "").trim();
  const existingJobId = String(values.ExistingJobId ?? "").trim();
  const waitForCompletion = Boolean(values.WaitForCompletion);
  const pollIntervalSeconds = Number(values.PollIntervalSeconds);
  const timeoutSeconds = Number(values.TimeoutSeconds);

  form.clearErrors(CREATE_JOB_FIELDS);

  if (!targetFlowVersionId)
    form.setError("TargetFlowVersionId", {
      type: "validate",
      message: "Agent is required",
    });

  if (!values.ExecuteOnCloud && !machine)
    form.setError("Machine", {
      type: "validate",
      message: "Machine is required when cloud execution is off",
    });

  if (jobInputData && !isValidJson(jobInputData))
    form.setError("JobInputData", {
      type: "validate",
      message: "Job Input Data must be a valid JSON",
    });

  if (existingJobId && !uuidRegex.test(existingJobId))
    form.setError("ExistingJobId", {
      type: "validate",
      message: "Existing Job ID must be a valid UUID",
    });

  if (waitForCompletion && (!Number.isInteger(pollIntervalSeconds) || pollIntervalSeconds < 1))
    form.setError("PollIntervalSeconds", {
      type: "validate",
      message: "Poll Interval must be a positive integer number of seconds",
    });
  else if (
    waitForCompletion &&
    Number.isInteger(timeoutSeconds) &&
    pollIntervalSeconds >= timeoutSeconds
  )
    form.setError("PollIntervalSeconds", {
      type: "validate",
      message: "Poll Interval must be less than the Timeout",
    });

  if (waitForCompletion && (!Number.isInteger(timeoutSeconds) || timeoutSeconds < 1))
    form.setError("TimeoutSeconds", {
      type: "validate",
      message: "Timeout must be a positive integer number of seconds",
    });
};

const validateSetVariableNode: NodeConfigValidator = (form) => {
  const variableName = String(form.getValues(SET_VARIABLE_NAME_FIELD) ?? "");
  const error = getSetVariableNameError(variableName);

  if (error) {
    form.setError(SET_VARIABLE_NAME_FIELD, { type: "validate", message: error });
  } else {
    form.clearErrors(SET_VARIABLE_NAME_FIELD);
  }
};

const nodeConfigValidators: Record<string, NodeConfigValidator> = {
  CreateJobNode: validateCreateJobNode,
  SetVariableNode: validateSetVariableNode,
};

// IMPORTANT NOTE: Create Job errors stay hidden until an edit; only nodes listed here warn on open.
const NODE_NAMES_REVALIDATED_ON_LOAD = new Set(["SetVariableNode"]);

/** Returns the node-specific validator for a node config form, when one exists. */
export const getNodeConfigValidator = (
  nodeUniqueName: string,
): ((form: UseFormReturn<FieldValues>) => void) | undefined => nodeConfigValidators[nodeUniqueName];

/** Re-applies node validation after the config-load reset clears form errors. */
export const revalidateNodeConfigFormOnLoad = (
  form: UseFormReturn<FieldValues>,
  nodeUniqueName: string,
) => {
  if (!NODE_NAMES_REVALIDATED_ON_LOAD.has(nodeUniqueName)) return;
  nodeConfigValidators[nodeUniqueName]?.(form);
};

/** Resets the config form to loaded values and restores any on-load validation error. */
export const resetNodeConfigForm = (
  form: UseFormReturn<FieldValues>,
  values: FieldValues,
  nodeUniqueName: string,
) => {
  form.reset(values);
  revalidateNodeConfigFormOnLoad(form, nodeUniqueName);
};
