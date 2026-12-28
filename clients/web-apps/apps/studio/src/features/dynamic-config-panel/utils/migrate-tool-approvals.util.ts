import type { DCPFieldSchemaType } from "../types/dcp-field-schema-type";
import { shouldLockToolApprovalToAuto } from "./tool-approval-lock.util";

type ToolApprovalMigration = {
  values: Record<string, unknown>;
  migratedFieldNames: string[];
};

const migrateActions = (actions: unknown[]): { actions: unknown[]; changed: boolean } => {
  let changed = false;
  const migratedActions = actions.map((action) => {
    if (!action || typeof action !== "object" || Array.isArray(action)) return action;
    const actionRecord = action as Record<string, unknown>;
    if (actionRecord.approval === "auto") return action;
    changed = true;
    return { ...actionRecord, approval: "auto" };
  });
  return { actions: migratedActions, changed };
};

const migrateToolConfig = (stored: unknown): { value: unknown; changed: boolean } => {
  if (!Array.isArray(stored)) return { value: stored, changed: false };

  let changed = false;
  const migratedTools = stored.map((entry) => {
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) return entry;
    const toolConfig = entry as Record<string, unknown>;
    if (!Array.isArray(toolConfig.actions)) return entry;
    const migrated = migrateActions(toolConfig.actions);
    if (!migrated.changed) return entry;
    changed = true;
    return { ...toolConfig, actions: migrated.actions };
  });
  return { value: changed ? migratedTools : stored, changed };
};

export const migrateToolApprovalsToAuto = (
  values: Record<string, unknown>,
  fields: DCPFieldSchemaType[],
  nodeName?: string,
): ToolApprovalMigration => {
  if (!shouldLockToolApprovalToAuto(nodeName)) {
    return { values, migratedFieldNames: [] };
  }

  let valuesChanged = false;
  const migratedValues = { ...values };
  const migratedFieldNames: string[] = [];

  for (const field of fields) {
    if (field.direction !== "Input" || field.type !== "tools-config-select") continue;
    const migrated = migrateToolConfig(values[field.name]);
    if (!migrated.changed) continue;
    valuesChanged = true;
    migratedFieldNames.push(field.name);
    migratedValues[field.name] = migrated.value;
  }

  return {
    values: valuesChanged ? migratedValues : values,
    migratedFieldNames,
  };
};
