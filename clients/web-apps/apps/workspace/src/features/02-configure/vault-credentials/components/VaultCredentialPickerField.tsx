import { CredentialPicker } from "@avplatform/ui/credential-picker";
import { useIsInsideCrudDialog } from "@avplatform/ui/crud-dialog";
import {
  type BaseFieldProps,
  FormControl,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
  crudDialogFieldClasses,
} from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { type FormFieldSizeType } from "@avplatform/ui/types";
import { KeyIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { type FieldPath, type FieldValues, useFormContext } from "react-hook-form";

import { BrandIcon } from "@/components/brand-icon/BrandIcon";
import { ROLE_OM, ROLE_TA, ROLE_TD } from "@/constants/roles";
import { useEnvironmentStore } from "@/stores/environment-store";

import { getVaultCredentialSelectOptions } from "../apis/vault-credential-select.apis";
import { VaultCredentialSelectDto } from "../dtos/vault-credential-select.dto";
import { useCreateVaultCredential } from "../hooks/useCreateVaultCredential.hook";
import { resolveVaultCredentialType } from "../utils/vault-credential-type.util";
import { getVaultCredentialAppIcon } from "../vault-credential-config/constants/vault-credential-app-icon-mapper.constant";

const CREDENTIAL_WRITER_ROLES = [ROLE_TA, ROLE_OM, ROLE_TD];
const NO_ROLES: string[] = [];

type VaultCredentialPickerFieldProps = BaseFieldProps & {
  /** The name of the form field. */
  name: FieldPath<FieldValues>;

  /** Provider whose stored credentials are listed; also seeds the create dialog. */
  credentialType?: string;

  placeholder?: string;

  disabled?: boolean;

  size?: FormFieldSizeType;

  className?: string;
};

/**
 * Searchable vault credential field with a pinned create action for credential writers.
 */
const VaultCredentialPickerField = ({
  name,
  label,
  credentialType,
  placeholder,
  size = "base",
  isRequired,
  description,
  disabled,
  className,
}: VaultCredentialPickerFieldProps) => {
  const { control } = useFormContext<FieldValues>();
  const { createVaultCredential } = useCreateVaultCredential();
  const userRoles = useUserSessionStore((state) => state.userSession?.userRoles) ?? NO_ROLES;
  const isProd = useEnvironmentStore((state) => state.env === "prod");
  const isInDialog = useIsInsideCrudDialog() && size === "base";

  const [selectOptions, setSelectOptions] = useState<VaultCredentialSelectDto[]>([]);
  const [isLoading, setLoading] = useState(true);
  const requestIdRef = useRef(0);

  const resolvedType = resolveVaultCredentialType(credentialType);
  // IMPORTANT NOTE: PROD blocks Configure creates, so the row would only open a blocked dialog.
  const canCreate = !isProd && userRoles.some((role) => CREDENTIAL_WRITER_ROLES.includes(role));

  const loadOptions = useCallback(() => {
    const requestId = ++requestIdRef.current;
    setLoading(true);

    getVaultCredentialSelectOptions(credentialType)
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
  }, [credentialType]);

  useEffect(() => {
    loadOptions();
  }, [loadOptions]);

  const iconPath = getVaultCredentialAppIcon(resolvedType);
  const optionIcon = iconPath ? (
    <BrandIcon iconPath={iconPath} className="size-4 shrink-0" />
  ) : (
    <KeyIcon className="size-4 shrink-0 text-muted-foreground" />
  );

  return (
    <FormField
      {...{ name, control }}
      render={({ field }) => (
        <FormItem size={size} className={cn(isInDialog && crudDialogFieldClasses.item)}>
          {label && <FormLabelExt {...{ size, label, disabled, isRequired, description }} />}
          <FormControl>
            <CredentialPicker
              value={field.value}
              onValueChange={field.onChange}
              options={selectOptions}
              onCreate={canCreate ? () => createVaultCredential(resolvedType) : undefined}
              onRefresh={loadOptions}
              isLoading={isLoading}
              disabled={disabled}
              placeholder={placeholder ?? "Select credential"}
              size={size}
              className={cn(isInDialog && crudDialogFieldClasses.selectTrigger, className)}
              ariaLabel={label ?? "Credential"}
              optionIcon={optionIcon}
              triggerRef={field.ref}
            />
          </FormControl>
          <FormMessage {...{ size }} />
        </FormItem>
      )}
    />
  );
};

VaultCredentialPickerField.displayName = "VaultCredentialPickerField";

export { VaultCredentialPickerField, type VaultCredentialPickerFieldProps };
