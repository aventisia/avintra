import { numericError, numericRegex, reqError } from "@avplatform/ui/utils";
import * as z from "zod";

export const twoFactorCodeZodSchema = z.object({
  code: z
    .string()
    .min(1, { message: reqError("Code") })
    .length(6, { message: "Enter all 6 digits" })
    .regex(numericRegex, { message: numericError("Code") }),
});
