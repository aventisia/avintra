import { InputOtpField } from "@avplatform/ui/form";
import { useEffect } from "react";
import { FormProvider, type UseFormReturn } from "react-hook-form";
import type * as z from "zod";

import type { twoFactorCodeZodSchema } from "../../constants/two-factor-code-zod-schema.constant";

type TwoFactorCodeFormProps = {
  form: UseFormReturn<z.infer<typeof twoFactorCodeZodSchema>>;
  formId: string;
  onSubmit: (code: string) => void;
  errorMessage: string | null;
  disabled?: boolean;
};

export const TwoFactorCodeForm = ({
  form,
  formId,
  onSubmit,
  errorMessage,
  disabled = false,
}: TwoFactorCodeFormProps) => {
  useEffect(() => {
    if (errorMessage) {
      form.reset({ code: "" });
      form.setError("code", { message: errorMessage }, { shouldFocus: true });
    } else {
      form.clearErrors("code");
    }
  }, [errorMessage, form]);

  return (
    <form id={formId} onSubmit={form.handleSubmit(({ code }) => onSubmit(code))} noValidate>
      <FormProvider {...form}>
        <fieldset disabled={disabled} className="flex flex-col gap-3.5">
          <InputOtpField
            name="code"
            maxLength={6}
            autoFocus
            autoComplete="one-time-code"
            aria-label="6-digit code"
            onComplete={() => void form.handleSubmit(({ code }) => onSubmit(code))()}
          >
            {null}
          </InputOtpField>
        </fieldset>
      </FormProvider>
    </form>
  );
};
