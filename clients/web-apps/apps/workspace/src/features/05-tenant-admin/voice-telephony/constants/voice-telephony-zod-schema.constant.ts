import { maxLenError, reqError } from "@avplatform/ui/utils";
import { z } from "zod";

const E164_PATTERN = /^\+[1-9]\d{6,14}$/;
const DOMAIN_PATTERN =
  /^(?=.{1,200}$)([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$/;

/**
 * Fewest options a DTMF menu may define.
 */
export const MIN_MENU_OPTIONS = 2;

/**
 * Most options a DTMF menu may define.
 */
export const MAX_MENU_OPTIONS = 9;

const optionalE164 = (label: string) =>
  z
    .string()
    .trim()
    .max(20, { message: maxLenError(label, 20) })
    .refine((value) => value.length === 0 || E164_PATTERN.test(value), {
      message: `${label} must be an E.164 phone number, e.g. +14155550123.`,
    });

/**
 * Zod schema for the tenant-wide Twilio telephony setting.
 */
export const telephonySettingZodSchema = z.object({
  twilioCredentialName: z
    .string()
    .trim()
    .min(1, { message: reqError("Twilio credential") }),
  callerIdNumber: optionalE164("Caller ID"),
  sipDomain: z
    .string()
    .trim()
    .max(200, { message: maxLenError("SIP domain", 200) })
    .refine((value) => value.length === 0 || DOMAIN_PATTERN.test(value), {
      message: "SIP domain must be a hostname, e.g. example.pstn.twilio.com.",
    }),
  sipFromNumber: optionalE164("SIP from number"),
});

/**
 * Zod schema for one tenant phone number that answers for one agent or a DTMF menu.
 */
export const phoneNumberZodSchema = z
  .object({
    phoneNumber: z
      .string()
      .trim()
      .min(1, { message: reqError("Phone number") })
      .max(20, { message: maxLenError("Phone number", 20) })
      .refine((value) => E164_PATTERN.test(value), {
        message: "Phone number must be an E.164 number, e.g. +14155550123.",
      }),
    routingMode: z.enum(["agent", "menu"]),
    flowId: z.string(),
    welcomeMessage: z.string().trim(),
    menuOptions: z
      .array(z.object({ flowId: z.string() }))
      .max(MAX_MENU_OPTIONS, { message: `A menu can have at most ${MAX_MENU_OPTIONS} options.` }),
  })
  .superRefine((values, context) => {
    if (values.routingMode === "agent") {
      if (!values.flowId)
        context.addIssue({
          code: z.ZodIssueCode.custom,
          path: ["flowId"],
          message: reqError("Voice agent"),
        });
      return;
    }

    if (values.welcomeMessage.length > 500)
      context.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["welcomeMessage"],
        message: maxLenError("Welcome message", 500),
      });

    if (values.menuOptions.length < MIN_MENU_OPTIONS)
      context.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["menuOptions"],
        message: `A menu needs at least ${MIN_MENU_OPTIONS} options.`,
      });

    values.menuOptions.forEach((option, index) => {
      if (!option.flowId)
        context.addIssue({
          code: z.ZodIssueCode.custom,
          path: ["menuOptions", index, "flowId"],
          message: reqError("Voice agent"),
        });
    });
  });

export type TelephonySettingFormValues = z.infer<typeof telephonySettingZodSchema>;
export type PhoneNumberFormValues = z.infer<typeof phoneNumberZodSchema>;
