import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import type * as z from "zod";

import { twoFactorCodeZodSchema } from "../constants/two-factor-code-zod-schema.constant";

export const useTwoFactorCodeForm = () =>
  useForm<z.infer<typeof twoFactorCodeZodSchema>>({
    resolver: zodResolver(twoFactorCodeZodSchema),
    defaultValues: { code: "" },
  });
