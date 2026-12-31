import { LoadingSpinner, Separator } from "@avplatform/ui";
import { SubmitButton } from "@avplatform/ui/buttons";
import { getConnectorDisplayName } from "@avplatform/ui/connector-display-name";
import { CrudDialogActions, useCrudDialogDirty } from "@avplatform/ui/crud-dialog";
import { Form, InputField, SwitchField } from "@avplatform/ui/form";
import { recordLabelClass } from "@avplatform/ui/record-sheet";
import { type CrudActionType } from "@avplatform/ui/types";
import { InfoIcon, SquaresFourIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { Controller } from "react-hook-form";
import { z } from "zod";

import InputWithCopy from "@/components/input-with-copy/InputWithCopy";
import { RenderField, shouldRenderField } from "@/features/dynamic-config-panel";
import { refineSubmittedIO } from "@/features/dynamic-config-panel/utils/refine-submitted-io";

import { useVaultCredentialScope } from "../../contexts/vault-credential-scope.context";
import { VaultCredentialAppsEnum } from "../../enums/vault-credential-apps.enum";
import {
  buildCustomApiToolPayload,
  customApiToolSchema,
} from "../constants/custom-api-tool-schema.constant";
import {
  getDistinctVaultCredentialAppSelectOptions,
  getTenantVaultCredentialAppSelectOptions,
} from "../constants/vault-credential-app-select-options.constant";
import { OAUTH_CREDENTIAL_TYPES } from "../constants/vault-credential-oauth-types.constant";
import { useAddVaultCredentialMutation } from "../hooks/useAddVaultCredentialMutation";
import { useUpdateVaultCredentialMutation } from "../hooks/useUpdateVaultCredentialMutation";
import { useVaultCredentialDynamicForm } from "../hooks/useVaultCredentialDynamicForm.hook";
import { AppSelector } from "./AppSelector";
import { CustomApiToolForm } from "./CustomApiToolForm";

interface VaultCredentialDynamicFormProps {
  rowId: string;
  crudAction: CrudActionType;
}

const VaultCredentialDynamicForm = ({ rowId, crudAction }: VaultCredentialDynamicFormProps) => {
  const [showOutputFields, setShowOutputFields] = useState(false);
  // IMPORTANT NOTE: The loader must stay visible for the whole submit lifecycle (API + OAuth
  // consent). `isPending` from react-query clears as soon as the API responds, but OAuth
  // credentials require the dialog to remain busy until consent completes.
  const [isSubmitting, setIsSubmitting] = useState(false);
  const { onCloseConfirmed } = useCrudDialogDirty();
  const scope = useVaultCredentialScope();
  const isAdminScope = scope !== "space";
  const isTenantOAuthApp = scope === "tenant";

  const {
    form,
    inputKeys,
    isFormReady,
    outputKeys,

    vaultCredentialConfig,
    // eslint-disable-next-line @typescript-eslint/no-unused-vars
    vaultCredentialConfigZodSchema,
    isLoading,
    watch,
    convertToObject,
    action,
    availabilityMessage,
    handleInputChange,
    isAvailable,
    isCheckPending,
    isDirty,
    vaultCredentialData,
  } = useVaultCredentialDynamicForm({ rowId, crudAction });

  const watchedValues = watch();

  useEffect(() => {
    const renderedOutputFields = vaultCredentialConfig.filter((field) =>
      shouldRenderField("Output", field, watchedValues),
    );

    setShowOutputFields(renderedOutputFields.map((field) => field.name).length > 0);
  }, [isFormReady, vaultCredentialConfig, watchedValues]);

  const {
    mutate,
    isComplete: isCreateComplete,
    hasFailed: hasCreateFailed,
  } = useAddVaultCredentialMutation();

  const {
    mutate: updateMutation,
    isPending: isUpdating,
    isComplete: isUpdateComplete,
    hasFailed: hasUpdateFailed,
  } = useUpdateVaultCredentialMutation();

  const isType = watch("selectedType")?.value;
  const isCustomApiToolSelected =
    isType === "CustomApiTool" || vaultCredentialData?.type === "CustomApiTool";
  const isOAuthCredential = Boolean(isType && OAUTH_CREDENTIAL_TYPES.has(isType));
  const hasApplicationAccessAlternative =
    isType === "Outlook" || isType === "Excel" || isType === "Sharepoint";

  const onSubmit = (formData: z.infer<typeof vaultCredentialConfigZodSchema>) => {
    setIsSubmitting(true);

    if (isCustomApiToolSelected) {
      // IMPORTANT NOTE: Use live form values instead of the parsed resolver output so
      // transient/initial empty schemas do not strip the CustomApiTool fields.
      const rawValues = form.getValues();

      const parsed = customApiToolSchema.safeParse(rawValues);
      if (!parsed.success) {
        setIsSubmitting(false);
        parsed.error.issues.forEach((issue) => {
          form.setError(issue.path.join(".") as string, { message: issue.message });
        });
        return;
      }

      const customValues = parsed.data;

      const payload = {
        id: crudAction === "update" ? rowId : undefined,
        type: VaultCredentialAppsEnum[VaultCredentialAppsEnum.CustomApiTool],
        name: customValues.name.trim(),
        description: customValues.description?.trim(),
        data: buildCustomApiToolPayload(customValues),
        isDisabled: customValues.isDisabled ?? false,
      };

      if (action === "create") {
        mutate(payload);
      } else {
        updateMutation(payload);
      }
      return;
    }

    const { inputs } = refineSubmittedIO("nodeUniqueName", formData, inputKeys, outputKeys);
    if (action == "create") {
      mutate({
        type: formData.selectedType?.value,
        name: formData.name,

        data: convertToObject(inputs) as unknown as {
          [key: string]: string | number | boolean | null;
        },
      });
    } else if (action == "update") {
      updateMutation({
        id: rowId,
        type: formData.selectedType?.value,
        name: formData.name,
        isDisabled: formData.isDisabled,
        data: convertToObject(inputs) as unknown as {
          [key: string]: string | number | boolean | null;
        },
      });
    }
  };

  useEffect(() => {
    const isComplete = action === "create" ? isCreateComplete : isUpdateComplete;
    if (!isComplete) return;

    setIsSubmitting(false);
    // A failed save keeps the dialog open so the entered values are not lost.
    const hasFailed = action === "create" ? hasCreateFailed : hasUpdateFailed;
    if (!hasFailed) onCloseConfirmed();
  }, [
    action,
    isCreateComplete,
    hasCreateFailed,
    isUpdateComplete,
    hasUpdateFailed,
    onCloseConfirmed,
  ]);

  return (
    <Form
      methods={form}
      onSubmit={form.handleSubmit(onSubmit)}
      disabled={isUpdating || isSubmitting}
    >
      {action === "create" && (
        <>
          <Controller
            name="selectedType"
            control={form.control}
            render={({ field }) => (
              <AppSelector
                defaultOpen={!field.value}
                options={
                  isAdminScope
                    ? getTenantVaultCredentialAppSelectOptions()
                    : getDistinctVaultCredentialAppSelectOptions()
                }
                selectedItem={field.value || null}
                onItemSelect={(item) => field.onChange(item)}
              />
            )}
          />
          {isType ? (
            <Separator />
          ) : (
            <div className="flex min-h-[22rem] flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-line px-6 text-center">
              <SquaresFourIcon className="mb-1 size-6 text-muted-foreground" />
              <p className="text-[13px] font-semibold text-ink">Select an app or service</p>
              <p className="text-[12px] text-muted-foreground">
                The fields it needs to connect appear here.
              </p>
            </div>
          )}
        </>
      )}
      {isType && isCustomApiToolSelected && (
        <CustomApiToolForm
          crudAction={crudAction}
          onNameChange={handleInputChange}
          availabilityMessage={availabilityMessage}
        />
      )}
      {isType && !isCustomApiToolSelected && isLoading && (
        <div className="flex items-center justify-center py-6">
          <LoadingSpinner className="size-5 text-primary" />
        </div>
      )}
      {isType && !isCustomApiToolSelected && !isLoading && (
        <>
          <InputField
            name="name"
            label="Unique name"
            placeholder="e.g. openai-production"
            description="Name cannot be modified after creation."
            autoFocus
            isRequired
            disabled={action !== "create"}
            onChangeCapture={(e) => handleInputChange(e.currentTarget.value)}
            nonErrorMessage={availabilityMessage}
          />
          {vaultCredentialConfig.map((field) => {
            const isUnsetTenantId =
              hasApplicationAccessAlternative &&
              field.name === "AzureTenantId" &&
              !vaultCredentialData?.data?.AzureTenantId;

            if (isUnsetTenantId || !shouldRenderField("Input", field, watchedValues)) {
              if (inputKeys.includes(field.name))
                inputKeys.splice(inputKeys.indexOf(field.name), 1);
              return null;
            }

            if (!inputKeys.includes(field.name)) inputKeys.push(field.name);

            return <RenderField key={field.name} {...field} />;
          })}
          {showOutputFields && (
            <div className="space-y-3 rounded-lg bg-sunken/80 px-3.5 py-3 ring-1 ring-line">
              <p className={recordLabelClass}>Outputs</p>
              {vaultCredentialConfig.map((field) => {
                if (!shouldRenderField("Output", field, watchedValues)) {
                  if (outputKeys.includes(field.name))
                    outputKeys.splice(outputKeys.indexOf(field.name), 1);
                  return null;
                }

                if (!outputKeys.includes(field.name)) outputKeys.push(field.name);

                return <RenderField key={field.name} {...field} />;
              })}
            </div>
          )}
        </>
      )}
      {isType && isOAuthCredential && (
        <>
          <div className="flex items-start gap-2 rounded-lg bg-selected px-3.5 py-3 text-[12.5px] leading-5 text-ink ring-1 ring-line">
            <InfoIcon className="mt-0.5 size-4 shrink-0" />
            {isTenantOAuthApp ? (
              <p>
                This is the {getConnectorDisplayName(isType)} OAuth app every user in your tenant
                connects their own account through. Users see only the consent screen, never the
                client secret.
                {isType === "Gmail" || isType === "Googledrive" || isType === "Googlecalendar"
                  ? " A Google Cloud app set to Internal only allows accounts in that Google Workspace; an External, unverified app shows Google's warning and is capped at 100 users."
                  : ""}
              </p>
            ) : (
              <p>
                After saving, a browser window opens where you sign in and grant access to your{" "}
                {getConnectorDisplayName(isType)} account. Complete the consent there before the
                credential can be used.
                {hasApplicationAccessAlternative
                  ? " Avintra then acts as you. For access without a sign-in, add a Microsoft 365 (application access) credential instead."
                  : ""}
              </p>
            )}
          </div>
          <InputWithCopy
            label="OAuth redirect URL"
            description={`Add this URL to the allowed redirect URIs in your ${getConnectorDisplayName(isType)} app configuration.`}
            value={`${window.location.origin}${import.meta.env.VITE_WORKSPACE_API_PATH}/integration/oauth-callback`}
          />
        </>
      )}
      {isType === "Microsoft365Application" && (
        <div className="flex items-start gap-2 rounded-lg bg-selected px-3.5 py-3 text-[12.5px] leading-5 text-ink ring-1 ring-line">
          <InfoIcon className="mt-0.5 size-4 shrink-0" />
          <p>
            No one signs in. Avintra acts as the application, with the permissions granted to it in
            Microsoft Entra ID. Used by the Microsoft Outlook, Excel and SharePoint (application
            access) steps and by email and message triggers.
          </p>
        </div>
      )}
      {isType && !isCustomApiToolSelected && action !== "create" && (
        <SwitchField
          name="isDisabled"
          label="Disable record"
          description="Disable this record if it's been outdated, or not required anymore"
        />
      )}
      <CrudDialogActions>
        <SubmitButton
          primaryText={action === "create" ? "Create credential" : "Save changes"}
          secondaryText={action === "create" ? "Creating..." : "Saving..."}
          isPending={isSubmitting}
          disabled={!isType || !isDirty || !isAvailable || isCheckPending}
        />
      </CrudDialogActions>
    </Form>
  );
};

export default VaultCredentialDynamicForm;
