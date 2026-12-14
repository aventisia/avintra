import { getFieldInputClassName, getFieldTextareaClassName } from "@avplatform/ui/lib";
import {
  ArrowSquareOutIcon,
  KeyIcon,
  PlugsConnectedIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";
import { useEffect, useId, useMemo, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FormField } from "@/components/card-dialog/FormField";
import { type DCPFieldSchemaType, getNodeConfig } from "@/features/dynamic-config-panel";

import { type ConnectorToolDto } from "../../dtos/connector-tool.dto";
import { ToolAuthenticationTypeEnum } from "../../enums/tool-authentication-type-enum";
import { ToolIcon } from "../ToolIcon";

type ConnectorConnectDialogProps = {
  connector: ConnectorToolDto;
  /** Starts the tenant OAuth app consent for this tool. */
  onOAuthConnect: () => Promise<void>;
  /** Saves key material, then creates and attaches the credential. */
  onKeyConnect: (name: string, data: Record<string, unknown>) => Promise<void>;
  onClose: () => void;
};

type FieldSpec = {
  name: string;
  label: string;
  type: "text" | "password" | "textarea";
  required: boolean;
  description?: string;
  defaultValue: string;
};

const toFieldSpec = (field: DCPFieldSchemaType): FieldSpec => ({
  name: field.name,
  label: field.label || field.name,
  type: field.type === "password" ? "password" : field.type === "textarea" ? "textarea" : "text",
  required: Boolean(field.required),
  description: field.description,
  defaultValue: typeof field.defaultValue === "string" ? field.defaultValue : "",
});

const customApiKeyFields = (
  authenticationType?: ToolAuthenticationTypeEnum | null,
): FieldSpec[] => {
  switch (authenticationType) {
    case ToolAuthenticationTypeEnum.Basic:
      return [
        { name: "username", label: "Username", type: "text", required: true, defaultValue: "" },
        { name: "password", label: "Password", type: "password", required: true, defaultValue: "" },
      ];
    case ToolAuthenticationTypeEnum.ApiKeyQuery:
      return [
        {
          name: "parameterName",
          label: "Parameter name",
          type: "text",
          required: true,
          defaultValue: "",
        },
        { name: "apiKey", label: "API key", type: "password", required: true, defaultValue: "" },
      ];
    case ToolAuthenticationTypeEnum.None:
      return [];
    case ToolAuthenticationTypeEnum.ApiKeyHeader:
    default:
      return [
        {
          name: "headerName",
          label: "Header name",
          type: "text",
          required: true,
          defaultValue: "Authorization",
        },
        { name: "apiKey", label: "API key", type: "password", required: true, defaultValue: "" },
      ];
  }
};

const toCustomApiToolData = (
  authenticationType: ToolAuthenticationTypeEnum | null | undefined,
  values: Record<string, string>,
): Record<string, unknown> => {
  switch (authenticationType) {
    case ToolAuthenticationTypeEnum.Basic:
      return {
        Type: authenticationType,
        Parameters: { username: values.username ?? "", password: values.password ?? "" },
      };
    case ToolAuthenticationTypeEnum.ApiKeyQuery:
      return {
        Type: authenticationType,
        Parameters: {
          parameterName: values.parameterName ?? "",
          apiKey: values.apiKey ?? "",
        },
      };
    case ToolAuthenticationTypeEnum.ApiKeyHeader:
      return {
        Type: authenticationType,
        Parameters: { headerName: values.headerName ?? "", apiKey: values.apiKey ?? "" },
      };
    case ToolAuthenticationTypeEnum.None:
      return { Type: authenticationType, Parameters: {} };
    case ToolAuthenticationTypeEnum.Bearer:
    default:
      return {
        Type: authenticationType ?? ToolAuthenticationTypeEnum.Bearer,
        Parameters: { token: values.token ?? "" },
      };
  }
};

/**
 * Connects a catalog entry: consent through the tenant OAuth app when one is
 * configured, or a key form for API-key tools. Both create a personal
 * credential that only the caller can use.
 */
export const ConnectorConnectDialog = ({
  connector,
  onOAuthConnect,
  onKeyConnect,
  onClose,
}: ConnectorConnectDialogProps) => {
  const nameFieldId = useId();
  const [name, setName] = useState(`${connector.name} personal`);
  const [values, setValues] = useState<Record<string, string>>({});
  const [fields, setFields] = useState<FieldSpec[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isBusy, setIsBusy] = useState<"oauth" | "key" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const isCustomTool = connector.type === "Custom" || connector.credentialType === "CustomApiTool";
  const canUseOAuth = connector.supportsOAuth && connector.tenantOAuthAppConfigured;
  const needsOAuthApp = connector.supportsOAuth && !connector.supportsApiKey;

  useEffect(() => {
    if (isCustomTool) {
      setFields(customApiKeyFields(connector.authenticationType));
      return;
    }
    if (!connector.credentialType || !connector.supportsApiKey) return;

    let isCurrent = true;
    setIsLoading(true);
    getNodeConfig(connector.credentialType)
      .then((config) => {
        if (!isCurrent) return;
        const specs = config.filter((field) => field.direction === "Input").map(toFieldSpec);
        setFields(specs);
        setValues(
          Object.fromEntries(specs.map((field) => [field.name, field.defaultValue] as const)),
        );
      })
      .catch(() => {
        if (isCurrent) setError("This connector's sign-in form could not be loaded.");
      })
      .finally(() => {
        if (isCurrent) setIsLoading(false);
      });
    return () => {
      isCurrent = false;
    };
  }, [
    connector.authenticationType,
    connector.credentialType,
    connector.supportsApiKey,
    isCustomTool,
  ]);

  const missingField = useMemo(
    () => fields.find((field) => field.required && !values[field.name]?.trim()),
    [fields, values],
  );

  const startOAuth = async () => {
    setIsBusy("oauth");
    setError(null);
    try {
      await onOAuthConnect();
      onClose();
    } catch (connectError) {
      setError(connectError instanceof Error ? connectError.message : String(connectError));
      setIsBusy(null);
    }
  };

  const saveKey = async () => {
    if (missingField) {
      setError(`${missingField.label} is required.`);
      return;
    }
    setIsBusy("key");
    setError(null);
    try {
      const data = isCustomTool
        ? toCustomApiToolData(connector.authenticationType, values)
        : Object.fromEntries(fields.map((field) => [field.name, values[field.name]?.trim() ?? ""]));
      await onKeyConnect(name.trim(), data);
      onClose();
    } catch (connectError) {
      setError(connectError instanceof Error ? connectError.message : String(connectError));
      setIsBusy(null);
    }
  };

  return (
    <CardDialog
      isOpen
      onClose={onClose}
      isDismissLocked={isBusy !== null}
      widthClassName="w-[min(32rem,calc(100vw-2rem))]"
      mark={
        <ToolIcon
          name={connector.name}
          iconUrl={connector.iconUrl ?? undefined}
          className="size-10"
        />
      }
      eyebrow="Connect"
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
              Only you can see or use this credential.
            </p>
          )}
          <CardDialogButton onClick={onClose} disabled={isBusy !== null}>
            Cancel
          </CardDialogButton>
        </>
      }
    >
      <div className="space-y-4">
        {canUseOAuth && (
          <div className="space-y-2 rounded-lg border border-line bg-sunken/60 p-3.5">
            <p className="text-[13px] font-medium text-ink">
              Sign in with your own {connector.name} account
            </p>
            <p className="text-[12px] leading-5 text-muted-foreground">
              A browser window opens to {connector.name}. Your admin's OAuth app authorises the
              connection; only your consent links it to you.
            </p>
            <CardDialogButton
              variant="primary"
              onClick={() => void startOAuth()}
              isBusy={isBusy === "oauth"}
              disabled={isBusy !== null}
            >
              <PlugsConnectedIcon className="size-4" />
              Connect with {connector.name}
            </CardDialogButton>
          </div>
        )}

        {needsOAuthApp && !canUseOAuth && (
          <div className="flex items-start gap-2 rounded-lg border border-warn/40 bg-warn/5 px-3.5 py-3 text-[12.5px] leading-5 text-ink">
            <WarningCircleIcon className="mt-0.5 size-4 shrink-0 text-warn" />
            <p>Ask your admin to set up {connector.name} on Tenant admin → Credentials.</p>
          </div>
        )}

        {connector.supportsApiKey && (
          <div className="space-y-3">
            {canUseOAuth && (
              <p className="text-[12px] font-medium text-muted-foreground">
                Or connect with a key instead
              </p>
            )}
            <FormField htmlFor={nameFieldId} label="Credential name">
              <input
                id={nameFieldId}
                data-autofocus
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={255}
                className={getFieldInputClassName(false)}
              />
            </FormField>
            {isLoading && (
              <p className="text-[12.5px] text-muted-foreground">Loading sign-in fields…</p>
            )}
            {fields.map((field) => {
              const fieldId = `${nameFieldId}-${field.name}`;
              return (
                <FormField
                  key={field.name}
                  htmlFor={fieldId}
                  label={field.label}
                  isOptional={!field.required}
                  hint={
                    field.description ? (
                      <span className="block pt-1.5 text-[12px] leading-5 text-muted-foreground">
                        {field.description}
                      </span>
                    ) : undefined
                  }
                >
                  {field.type === "textarea" ? (
                    <textarea
                      id={fieldId}
                      value={values[field.name] ?? ""}
                      onChange={(event) =>
                        setValues((current) => ({ ...current, [field.name]: event.target.value }))
                      }
                      className={getFieldTextareaClassName(false)}
                    />
                  ) : (
                    <input
                      id={fieldId}
                      type={field.type}
                      autoComplete="off"
                      value={values[field.name] ?? ""}
                      onChange={(event) =>
                        setValues((current) => ({ ...current, [field.name]: event.target.value }))
                      }
                      className={getFieldInputClassName(false)}
                    />
                  )}
                </FormField>
              );
            })}
            {!isLoading && fields.length === 0 && !isCustomTool && connector.supportsApiKey && (
              <p className="text-[12.5px] text-muted-foreground">
                This connector needs no extra sign-in details.
              </p>
            )}
            <CardDialogButton
              variant={canUseOAuth ? "secondary" : "primary"}
              onClick={() => void saveKey()}
              isBusy={isBusy === "key"}
              disabled={isBusy !== null || isLoading || !name.trim()}
            >
              <KeyIcon className="size-4" />
              Save and connect
            </CardDialogButton>
          </div>
        )}

        {!connector.supportsApiKey && !connector.supportsOAuth && (
          <p className="text-[12.5px] text-muted-foreground">
            This connector does not accept a credential yet.
          </p>
        )}
        {canUseOAuth && (
          <p className="flex items-center gap-1.5 text-[11.5px] leading-5 text-muted-foreground">
            <ArrowSquareOutIcon className="size-3.5 shrink-0" />
            Google Workspace apps set to Internal only allow accounts in that workspace; External
            apps show Google&apos;s warning and are capped at 100 users.
          </p>
        )}
      </div>
    </CardDialog>
  );
};
