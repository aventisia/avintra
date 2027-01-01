import { CredentialPicker, type CredentialPickerOption } from "@avplatform/ui/credential-picker";
import {
  BaseFieldProps,
  FormControl,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
} from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import { type FormFieldSizeType } from "@avplatform/ui/types";
import { getVaultCredentialAppIcon } from "@avplatform/ui/vault-credential-icons";
import { KeyIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { FieldPath, FieldValues, useFormContext } from "react-hook-form";

import { useCurrentFlowStore } from "@/stores/current-flow-store";
import { BUNDLED_ICON_DARK_BG_CLASS, resolveAssetSrc } from "@/utils/resolve-asset-src.util";

import { getVaultCredentialSelectOptions } from "../../apis/vault-credential-select.apis.ts";
import { VaultCredentialSelectDto } from "../../dtos/vault-credential-select.dto";
import { useCreateVaultCredential } from "../../hooks/useCreateVaultCredential.hook";
import { useDynamicConfigPanelStore } from "../../stores/dcp-store";
import {
  isApplicationAccessField,
  resolveVaultCredentialType,
} from "../../utils/vault-credential.util";

type VaultCredentialSelectFieldProps = BaseFieldProps & {
  /** The name of the form field. */
  name: FieldPath<FieldValues>;

  /** The placeholder for the select field. */
  placeholder?: string;

  modelProvider?: string;

  /** Names the connector whose credentials to list, in place of the selected node. */
  connectorName?: string;

  disabled?: boolean;

  size?: FormFieldSizeType;

  className?: string;
};

/**
 * Searchable vault credential field with an inline create-credential action.
 */
const VaultCredentialSelectField = ({
  name,
  label,
  size = "sm",
  isRequired,
  description,
  disabled,
  placeholder,
  modelProvider,
  connectorName,
  className,
}: VaultCredentialSelectFieldProps) => {
  const { control } = useFormContext<FieldValues>();
  const nodeName = useDynamicConfigPanelStore((state) => state.nodeData?.name);
  const { createVaultCredential } = useCreateVaultCredential();

  const [selectOptions, setSelectOptions] = useState<VaultCredentialSelectDto[]>([]);
  const [isLoading, setLoading] = useState<boolean>(true);
  const requestIdRef = useRef(0);

  const fieldProvider = name.includes("credential_name")
    ? modelProvider
    : name.replace("__CredentialName__", "");
  const credentialType = resolveVaultCredentialType(fieldProvider, connectorName ?? nodeName);
  const applicationAccess = isApplicationAccessField(fieldProvider);

  const flowId = useCurrentFlowStore((state) => state.currentFlow.id);

  const loadOptions = useCallback(() => {
    // IMPORTANT NOTE: do not request credentials for an unknown provider; the field
    // stays disabled until a tool or model is selected.
    if (disabled) {
      requestIdRef.current += 1;
      setSelectOptions([]);
      setLoading(false);
      return;
    }

    const requestId = ++requestIdRef.current;
    setLoading(true);

    getVaultCredentialSelectOptions(credentialType, flowId, applicationAccess)
      .then((data) => {
        if (requestId !== requestIdRef.current) return;
        setSelectOptions(data?.data ?? []);
        setLoading(false);
      })
      .catch((err) => {
        if (requestId !== requestIdRef.current) return;
        console.error("Failed to fetch credentials", err);
        setSelectOptions([]);
        setLoading(false);
      });
  }, [applicationAccess, credentialType, disabled, flowId]);

  useEffect(() => {
    loadOptions();
  }, [loadOptions]);

  // IMPORTANT NOTE: the images are the ones the vault shows, served by the Workspace app.
  const workspacePath = (import.meta.env.VITE_WORKSPACE_PATH ?? "/workspace/").replace(/\/$/, "");
  const renderOptionIcon = ({ type }: CredentialPickerOption) => {
    const iconSrc = resolveAssetSrc(getVaultCredentialAppIcon(type), workspacePath);
    return iconSrc ? (
      <img
        src={iconSrc}
        alt=""
        className={cn("size-4 shrink-0 object-contain", BUNDLED_ICON_DARK_BG_CLASS)}
      />
    ) : (
      <KeyIcon className="size-4 shrink-0 text-muted-foreground" />
    );
  };

  return (
    <FormField
      {...{ name, control }}
      render={({ field }) => {
        const isDisabled = Boolean(disabled) || field.disabled;
        return (
          <FormItem {...{ size }}>
            {label && (
              <FormLabelExt {...{ size, label, disabled: isDisabled, isRequired, description }} />
            )}
            <FormControl>
              <CredentialPicker
                value={field.value}
                onValueChange={(value) => {
                  if (isDisabled) return;
                  field.onChange(value);
                }}
                options={selectOptions}
                onCreate={() => {
                  if (isDisabled) return;
                  createVaultCredential(
                    applicationAccess ? "Microsoft365Application" : credentialType,
                  );
                }}
                onRefresh={loadOptions}
                isLoading={isLoading}
                emptyMessage={
                  flowId
                    ? "No credential is available to this agent. In Workspace → Vault, use a credential's Assign agents to add it."
                    : undefined
                }
                disabled={isDisabled}
                placeholder={placeholder ?? "Select credential"}
                size={size}
                className={className}
                ariaLabel={label ?? "Credential"}
                optionIcon={renderOptionIcon}
                triggerRef={field.ref}
              />
            </FormControl>
            <FormMessage {...{ size }} />
          </FormItem>
        );
      }}
    />
  );
};

VaultCredentialSelectField.displayName = "VaultCredentialSelectField";

export { VaultCredentialSelectField, type VaultCredentialSelectFieldProps };
