import { maxLenError, reqError, skillNameError, skillNameRegex } from "@avplatform/ui/utils";
import { z } from "zod";

/**
 * Represents the Zod object's item schema for a skill name.
 */
export const skillNameSchema = z
  .string()
  .min(1, { message: reqError("Name") })
  .max(255, { message: maxLenError("Name", 255) })
  .regex(skillNameRegex, {
    message: skillNameError("Name"),
  });

/**
 * Represents the Zod schema for a skill entry.
 */
export const skillZodSchema = z.object({
  id: z.string(),
  name: skillNameSchema,
  description: z.string().optional(),
  folderId: z.string().optional(),
  isDisabled: z.boolean().default(false).optional(),
  isTenantWideAccess: z.boolean().default(false).optional(),
  createdBy: z.string(),
  createdOn: z.date(),
  lastModifiedBy: z.string(),
  lastModifiedOn: z.date(),
});

/**
 * Represents the Zod object's item schema for a GitHub skill import URL.
 */
export const githubUrlSchema = z
  .string()
  .min(1, { message: reqError("GitHub URL") })
  .max(2048, { message: maxLenError("GitHub URL", 2048) })
  .refine(
    (url) => {
      try {
        const parsed = new URL(url);
        if (parsed.protocol !== "https:") return false;
        const host = parsed.hostname.toLowerCase();
        return (
          host === "github.com" || host === "www.github.com" || host === "raw.githubusercontent.com"
        );
      } catch {
        return false;
      }
    },
    { message: "Enter a public github.com or raw.githubusercontent.com URL" },
  );

/**
 * Represents the Zod schema for importing a skill from GitHub.
 */
export const skillGitHubImportZodSchema = z.object({
  name: skillNameSchema,
  description: z.string().optional(),
  folderId: z.string().optional(),
  githubUrl: githubUrlSchema,
});
