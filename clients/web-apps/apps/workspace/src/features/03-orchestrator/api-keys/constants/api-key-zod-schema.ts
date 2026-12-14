import { flexibleNameError, flexibleNameRegex, maxLenError, reqError } from "@avplatform/ui/utils";
import { z } from "zod";

import { normalizeWidgetOrigins } from "../utils/api-key-widget-scope.util";

/**
 * Zod schema for creating or updating an API key.
 */
export const apiKeyZodSchema = z
  .object({
    id: z.string(),
    name: z
      .string()
      .trim()
      .min(1, { message: reqError("Name") })
      .max(255, { message: maxLenError("Name", 255) })
      .regex(flexibleNameRegex, { message: flexibleNameError("Name") }),
    expiresAt: z
      .date()
      .nullable()
      .refine((value) => !value || value > new Date(), "Expiration date must be in the future.")
      .or(z.literal(null)),
    permissions: z
      .object({
        machineAuth: z.boolean(),
        webhookTrigger: z.boolean(),
        createQueueWorkItem: z.boolean(),
        cloudExecution: z.boolean(),
        widgetSession: z.boolean(),
      })
      .nullable(),
    flowId: z.string().nullable(),
    allowedOrigins: z.array(z.string()),
    keyPrefix: z.string().nullable().optional(),
    lastUsedAt: z.string().nullable().optional(),
    isRevoked: z.boolean(),
    createdBy: z.string().nullable().optional(),
    createdOn: z.string().nullable().optional(),
    lastModifiedBy: z.string().nullable().optional(),
    lastModifiedOn: z.string().nullable().optional(),
  })
  .superRefine((values, context) => {
    if (values.permissions?.widgetSession) {
      if (!values.flowId)
        context.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Choose the voice agent the widget answers for.",
          path: ["flowId"],
        });

      if (values.allowedOrigins.length === 0)
        context.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Add at least one allowed origin.",
          path: ["allowedOrigins"],
        });
      else if (!normalizeWidgetOrigins(values.allowedOrigins))
        context.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Each origin must be a bare http or https origin.",
          path: ["allowedOrigins"],
        });
      return;
    }

    if (values.flowId || values.allowedOrigins.length > 0) {
      context.addIssue({
        code: z.ZodIssueCode.custom,
        message: "Widget scope requires the voice widget permission.",
        path: ["permissions", "widgetSession"],
      });
    }
  });

/**
 * Type alias inferred from the API key Zod schema (used for form values).
 */
export type ApiKeyFormValues = z.infer<typeof apiKeyZodSchema>;
