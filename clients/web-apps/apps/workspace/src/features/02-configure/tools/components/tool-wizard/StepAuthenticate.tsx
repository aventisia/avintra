import { CredentialPicker } from "@avplatform/ui/credential-picker";
import { crudDialogFieldClasses } from "@avplatform/ui/form";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import { KeyIcon } from "@phosphor-icons/react";
import { useId } from "react";

import { FormField } from "@/components/card-dialog/FormField";
import {
  useCanCreateVaultCredential,
  useCreateVaultCredential,
} from "@/features/02-configure/vault-credentials";

import { ToolAuthenticationTypeEnum } from "../../enums/tool-authentication-type-enum";
import { useFetchCustomApiCredentials } from "../../hooks/useFetchCustomApiCredentials.hook";
import { useToolWizardStore } from "../../stores/tool-wizard.store";
import { FieldHint } from "./FieldHint";

const NO_CREDENTIAL = "__no-credential__";
const NO_CREDENTIAL_OPTION = { value: NO_CREDENTIAL, label: "No credential" };

const authOptions = [
  { label: "No authentication", value: ToolAuthenticationTypeEnum.None },
  { label: "API key (header)", value: ToolAuthenticationTypeEnum.ApiKeyHeader },
  { label: "API key (query)", value: ToolAuthenticationTypeEnum.ApiKeyQuery },
  { label: "Bearer token", value: ToolAuthenticationTypeEnum.Bearer },
  { label: "Basic authentication", value: ToolAuthenticationTypeEnum.Basic },
];

/**
 * Authentication step: how the tool signs requests and which vault credential it uses.
 */
export const StepAuthenticate = () => {
  const fieldId = useId();
  const authTypeId = `${fieldId}-auth-type`;
  const credentialId = `${fieldId}-credential`;
  const { draftTool, setDraftTool } = useToolWizardStore();
  const {
    data: customApiCredentials,
    isFetching,
    refreshCredentials,
  } = useFetchCustomApiCredentials();
  const { createVaultCredential } = useCreateVaultCredential();
  const canCreateCredential = useCanCreateVaultCredential();

  if (!draftTool) {
    return (
      <p className="text-[13px] text-muted-foreground">No tool draft loaded. Go back to step 1.</p>
    );
  }

  const handleAuthChange = (value: string) => {
    setDraftTool({
      ...draftTool,
      authenticationType: value as ToolAuthenticationTypeEnum,
    });
  };

  const handleCredentialChange = (value: string) => {
    setDraftTool({
      ...draftTool,
      credentialName: value === NO_CREDENTIAL ? "" : value,
    });
  };

  const credentialOptions = [
    ...(draftTool.credentialName ? [NO_CREDENTIAL_OPTION] : []),
    ...(customApiCredentials ?? []),
  ];

  return (
    <div className="space-y-4">
      <FormField
        htmlFor={authTypeId}
        label="Authentication type"
        hint={<FieldHint>How the tool signs its requests to the API.</FieldHint>}
      >
        <Select
          value={draftTool.authenticationType ?? ToolAuthenticationTypeEnum.None}
          onValueChange={handleAuthChange}
        >
          <SelectTrigger id={authTypeId} className={crudDialogFieldClasses.selectTrigger}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {authOptions.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </FormField>

      <FormField
        htmlFor={credentialId}
        label="Credential"
        isOptional
        hint={
          <FieldHint>
            Custom API tool credentials are managed in <strong>Configure › Vaults</strong>.
          </FieldHint>
        }
      >
        <CredentialPicker
          id={credentialId}
          value={draftTool.credentialName || NO_CREDENTIAL}
          onValueChange={handleCredentialChange}
          options={credentialOptions}
          onCreate={canCreateCredential ? () => createVaultCredential("CustomApiTool") : undefined}
          onRefresh={refreshCredentials}
          isLoading={isFetching}
          placeholder="No credential"
          ariaLabel="Credential"
          optionIcon={<KeyIcon className="size-4 shrink-0 text-muted-foreground" />}
          className={crudDialogFieldClasses.selectTrigger}
        />
      </FormField>
    </div>
  );
};
