import { getFieldInputClassName } from "@avplatform/ui/lib";
import { KeyIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FormField } from "@/components/card-dialog/FormField";

import { getPersonalCredentialOptions } from "../../apis/tools.apis";
import { type ConnectorToolDto } from "../../dtos/connector-tool.dto";
import { ToolIcon } from "../ToolIcon";

type ConnectorSelectCredentialDialogProps = {
  connector: ConnectorToolDto;
  onAttach: (credentialId: string) => Promise<void>;
  onClose: () => void;
};

/**
 * Attaches a credential the caller already has access to, limited to the
 * credential type the tool needs. Personal credentials are listed by the
 * server only for their owner.
 */
export const ConnectorSelectCredentialDialog = ({
  connector,
  onAttach,
  onClose,
}: ConnectorSelectCredentialDialogProps) => {
  const fieldId = useId();
  const [credentialId, setCredentialId] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const options = useQuery({
    queryKey: ["connector-credential-options", connector.credentialType],
    queryFn: () => getPersonalCredentialOptions(connector.credentialType ?? undefined),
    staleTime: 15_000,
  });
  const choices = options.data?.data ?? [];

  const attach = async () => {
    if (!credentialId) {
      setError("Select a credential.");
      return;
    }
    setIsSaving(true);
    setError(null);
    try {
      await onAttach(credentialId);
      onClose();
    } catch (attachError) {
      setError(attachError instanceof Error ? attachError.message : String(attachError));
      setIsSaving(false);
    }
  };

  return (
    <CardDialog
      isOpen
      onClose={onClose}
      isDismissLocked={isSaving}
      widthClassName="w-[min(30rem,calc(100vw-2rem))]"
      mark={
        <ToolIcon
          name={connector.name}
          iconUrl={connector.iconUrl ?? undefined}
          className="size-10"
        />
      }
      eyebrow="Select existing"
      title={connector.name}
      footer={
        <>
          {error ? (
            <p className="flex min-w-0 items-center gap-1.5 text-[12.5px] font-medium text-bad">
              <WarningCircleIcon className="size-4 shrink-0" />
              <span className="truncate">{error}</span>
            </p>
          ) : (
            <p className="text-[12.5px] text-muted-foreground">
              Only credentials of the matching type are listed.
            </p>
          )}
          <div className="flex shrink-0 items-center gap-2">
            <CardDialogButton onClick={onClose} disabled={isSaving}>
              Cancel
            </CardDialogButton>
            <CardDialogButton
              variant="primary"
              onClick={() => void attach()}
              isBusy={isSaving}
              disabled={isSaving || !credentialId}
            >
              <KeyIcon className="size-4" />
              Attach
            </CardDialogButton>
          </div>
        </>
      }
    >
      <FormField htmlFor={fieldId} label="Credential">
        {options.isLoading ? (
          <p className="text-[12.5px] text-muted-foreground">Loading credentials…</p>
        ) : choices.length === 0 ? (
          <p className="text-[12.5px] text-muted-foreground">
            You have no credential of this type yet. Connect the tool to create one.
          </p>
        ) : (
          <select
            id={fieldId}
            value={credentialId}
            data-autofocus
            onChange={(event) => setCredentialId(event.target.value)}
            className={getFieldInputClassName(false)}
          >
            <option value="">Select a credential</option>
            {choices.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        )}
      </FormField>
    </CardDialog>
  );
};
