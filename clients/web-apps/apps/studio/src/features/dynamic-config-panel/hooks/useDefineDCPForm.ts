import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { FieldValues, UseFormReturn, useForm } from "react-hook-form";
import { ZodTypeAny, z } from "zod";
import { useShallow } from "zustand/react/shallow";

import {
  DCPFieldSchemaType,
  generateZodSchema,
  getDefaultValuesForForm,
  getNodeConfig,
  useDynamicConfigPanelStore,
  withVoiceAgentEngineRefinement,
} from "..";
import { onErrorFieldsJson } from "../constants/OnErrorFields";
import { TEXT_AI_NODE_NAME } from "../constants/ai-node-names.constant";
import { NodeConfigSchemaType } from "../types/node-config-schema-type";
import { migrateToolApprovalsToAuto } from "../utils/migrate-tool-approvals.util";
import { resetNodeConfigForm } from "../utils/node-config-validation.util";
import { useFlushNodeConfig } from "./useFlushNodeConfig";
import { useNodeConfigValidation } from "./useNodeConfigValidation.hook";
import { useRegisterFormFlush } from "./useRegisterFormFlush";

/**
 * Defines the generic node config form: loads the node-type schema, builds
 * validation, and publishes dirty state for the panel boundary guards.
 */
export const useDefineDCPForm = (args?: {
  beforeFlush?: (form: UseFormReturn<FieldValues>) => boolean | void;
  readOnly?: boolean;
}) => {
  const readOnly = args?.readOnly ?? false;

  // Get node unique name state (required to get config panel data)
  const { nodeId, nodeData, nodeLabel, selectedTab, setSelectedTab } = useDynamicConfigPanelStore(
    useShallow((state) => ({
      nodeId: state.nodeId,
      nodeData: state.nodeData,
      nodeLabel: state.nodeLabel,

      selectedTab: state.selectedTab,
      setSelectedTab: state.setSelectedTab,
    })),
  );

  // Get name (activityName) from nodeData
  const nodeUniqueName = nodeData?.name ?? "activityName";

  // Local state for node config and zod schema
  const [nodeConfig, setNodeConfig] = useState<NodeConfigSchemaType>({
    fields: [],
  });

  const [isLoading, setIsLoading] = useState(false);

  const [hasLoadError, setHasLoadError] = useState(false);

  const [tabKeys, setTabKeys] = useState<string[]>(["Inputs"]);

  const [isFormReady, setIsFormReady] = useState(false); // Flag to check if form is ready with default values. It is important to set default value to all fields to avoid error - "A component is changing an uncontrolled input to be controlled".
  const [nodeConfigZodSchema, setNodeConfigZodSchema] = useState<
    z.ZodObject<Record<string, ZodTypeAny>>
  >(() => z.object({}));
  const [nodeConfigResolverSchema, setNodeConfigResolverSchema] = useState<ZodTypeAny>(() =>
    z.object({}),
  );

  // Fetch config on mount or when nodeData changes
  useEffect(() => {
    // nodeUniqueName is not available
    if (!nodeUniqueName) return;

    setIsLoading(true);
    setIsFormReady(false);
    setHasLoadError(false);

    const getErrorFieldJson = (errorHandling?: string): DCPFieldSchemaType[] => {
      if (errorHandling == "standard") return onErrorFieldsJson;
      //TODO: Add other errorFieldsJson if more
      else return [];
    };

    // Get node config from API and Set node config and zod schema
    getNodeConfig(nodeUniqueName)
      .then((config: NodeConfigSchemaType) => {
        if (!config) {
          setHasLoadError(true);
          return;
        }

        const updatedConfig = {
          ...config,
          fields: [...config.fields, ...getErrorFieldJson(config?.errorHandling)],
        };

        setNodeConfig(updatedConfig);
        const baseSchema = generateZodSchema(updatedConfig.fields);
        setNodeConfigZodSchema(baseSchema);
        setNodeConfigResolverSchema(
          withVoiceAgentEngineRefinement(baseSchema, updatedConfig.fields),
        );
      })
      .catch(() => {
        setHasLoadError(true);
      })
      .finally(() => {
        setIsLoading(false);
      });
  }, [nodeUniqueName, nodeId]);

  // Get input and output keys (required at the time of form submission)
  const inputKeys: string[] = nodeConfig?.fields
    ?.filter((f) => f.direction === "Input")
    .map((f) => f.name);

  const outputKeys: string[] = nodeConfig?.fields
    ?.filter((f) => f.direction === "Output")
    .map((f) => f.name);

  // Define form with zod schema
  const form = useForm<z.infer<typeof nodeConfigZodSchema>>({
    resolver: zodResolver(nodeConfigResolverSchema),
    disabled: readOnly,
  });

  // Reset form values when nodeConfig or inputs/outputs change
  useEffect(() => {
    if (nodeConfig.fields.length > 0 && Object.keys(nodeConfigZodSchema.shape).length > 0) {
      const loadedValues = getDefaultValuesForForm(
        nodeConfig.fields,
        nodeData?.inputs ?? [],
        nodeData?.outputs ?? [],
      );
      const migration = migrateToolApprovalsToAuto(loadedValues, nodeConfig.fields, nodeUniqueName);
      const formValues = form as unknown as UseFormReturn<FieldValues>;
      resetNodeConfigForm(formValues, loadedValues, nodeUniqueName);
      for (const fieldName of migration.migratedFieldNames) {
        formValues.setValue(fieldName, migration.values[fieldName], {
          shouldDirty: nodeUniqueName === TEXT_AI_NODE_NAME,
          shouldValidate: true,
        });
      }
      setIsFormReady(true); // Set form ready to true after resetting the form
    }

    // generate tabs list form fields category
    const uniqueTabKeys = [
      ...new Set(nodeConfig.fields?.map((item) => (item?.category ?? "Inputs") as string)),
    ].filter(Boolean);

    // Move "Inputs" to the front if it exists
    uniqueTabKeys.sort((a) => (a === "Inputs" ? -1 : 1));

    setTabKeys(uniqueTabKeys);
    setSelectedTab(uniqueTabKeys[0]);
  }, [nodeConfig]);

  // Destructor form values and methods
  const { watch } = form;

  // The node name is stored in the DCP store, not in react-hook-form, so a
  // rename alone never makes formState dirty. Track it explicitly.
  const isLabelDirty = !!nodeLabel && nodeLabel !== nodeData?.label;

  /** Commits the open config form into the canvas store at panel boundaries. */
  const { flushNow } = useFlushNodeConfig({
    form: form as unknown as UseFormReturn<FieldValues>,
    nodeId,
    nodeUniqueName,
    inputKeys,
    outputKeys,
    nodeLabel,
    isLabelDirty,
    beforeFlush: args?.beforeFlush,
    readOnly,
  });

  // Expose the latest flush to boundary handlers (panel close / node switch /
  // tab switch / before Test / before Save).
  useRegisterFormFlush(flushNow, !readOnly);

  useNodeConfigValidation(form as unknown as UseFormReturn<FieldValues>, nodeUniqueName, !readOnly);

  // Publish dirty state for the navigation guard (X / Escape / node switch).
  // Reading formState.isDirty during render subscribes to dirty updates.
  const isFormDirtyNow = !readOnly && (form.formState.isDirty || isLabelDirty);
  useEffect(() => {
    useDynamicConfigPanelStore.getState().setIsFormDirty(isFormDirtyNow);
    return () => {
      useDynamicConfigPanelStore.getState().setIsFormDirty(false);
    };
  }, [isFormDirtyNow]);

  // Return form and methods
  return {
    form,
    watch,
    flushNow,
    nodeConfig,
    isFormReady,
    hasLoadError,
    nodeUniqueName,
    inputKeys,
    outputKeys,
    isLoading,
    tabKeys,
    selectedTab,
    setSelectedTab,
  };
};
