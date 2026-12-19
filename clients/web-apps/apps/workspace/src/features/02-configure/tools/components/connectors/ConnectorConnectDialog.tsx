import {
  OPTION_CARD,
  OPTION_CARD_FOCUS,
  OPTION_CARD_IDLE,
  OPTION_CARD_SELECTED,
  cn,
  getFieldInputClassName,
  getFieldTextareaClassName,
} from "@avplatform/ui/lib";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import {
  InfoIcon,
  KeyIcon,
  LockKeyIcon,
  PlugsConnectedIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FormField } from "@/components/card-dialog/FormField";
import { StatusLine } from "@/components/card-dialog/StatusLine";
import { type DCPFieldSchemaType, getNodeConfig } from "@/features/dynamic-config-panel";

import { getPersonalCredentialOptions } from "../../apis/tools.apis";
import { type ConnectorToolDto } from "../../dtos/connector-tool.dto";
import { ToolAuthenticationTypeEnum } from "../../enums/tool-authentication-type-enum";
import { connectorNeedsCredential } from "../../utils/connector-readiness.util";
import { ToolIcon } from "../ToolIcon";

type ConnectorConnectDialogProps = {
  connector: ConnectorToolDto;
  /** Starts the tenant OAuth app consent for this tool. */
  onOAuthConnect: () => Promise<void>;
  /** Saves key material, then creates and attaches the credential. */
  onKeyConnect: (name: string, data: Record<string, unknown>) => Promise<void>;
  /** Attaches a vault credential the caller already has access to. */
  onAttachCredential: (credentialId: string) => Promise<void>;
  onClose: () => void;
};

type ConnectMethod = "existing" | "oauth" | "key";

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
): Record<string, unknown> | null => {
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
      return null;
    case ToolAuthenticationTypeEnum.Bearer:
    default:
      return {
        Type: authenticationType ?? ToolAuthenticationTypeEnum.Bearer,
        Parameters: { token: values.token ?? "" },
      };
  }
};

const METHOD_ICONS = {
  existing: KeyIcon,
  oauth: PlugsConnectedIcon,
  key: LockKeyIcon,
} as const;

/**
 * Connects a catalog entry through one chosen method: attach an existing vault
 * credential, consent through the tenant OAuth app, or save an API key. The
 * choice reads like the platform's option cards and the single primary action
 * lives in the footer; created credentials are personal to the caller.
 */
export const ConnectorConnectDialog = ({
  connector,
  onOAuthConnect,
  onKeyConnect,
  onAttachCredential,
  onClose,
}: ConnectorConnectDialogProps) => {
  const nameFieldId = useId();
  const existingFieldId = useId();
  const bodyRef = useRef<HTMLDivElement>(null);
  const [name, setName] = useState(`${connector.name} personal`);
  const [values, setValues] = useState<Record<string, string>>({});
  const [fields, setFields] = useState<FieldSpec[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isBusy, setIsBusy] = useState<ConnectMethod | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [method, setMethod] = useState<ConnectMethod | undefined>(undefined);
  const [selectedCredentialId, setSelectedCredentialId] = useState(connector.credentialId ?? "");

  const noCredentialRequired = !connectorNeedsCredential(connector);
  const canAttachExisting = Boolean(connector.userToolId && connector.credentialType);
  const credentialOptions = useQuery({
    queryKey: ["connector-credential-options", connector.credentialType],
    queryFn: () => getPersonalCredentialOptions(connector.credentialType ?? undefined),
    enabled: canAttachExisting,
    staleTime: 15_000,
  });
  const existingChoices = credentialOptions.data?.data ?? [];

  const isCustomTool = connector.type === "Custom" || connector.credentialType === "CustomApiTool";
  const canUseOAuth = connector.supportsOAuth && connector.tenantOAuthAppConfigured;
  const needsOAuthApp = connector.supportsOAuth && !connector.supportsApiKey;

  const methods = useMemo(() => {
    const available: { id: ConnectMethod; title: string }[] = [];
    if (canAttachExisting && existingChoices.length > 0) {
      available.push({ id: "existing", title: "Existing" });
    }
    if (canUseOAuth) {
      available.push({ id: "oauth", title: "Sign in" });
    }
    if (connector.supportsApiKey) {
      available.push({ id: "key", title: "Add new" });
    }
    return available;
  }, [canAttachExisting, canUseOAuth, connector.supportsApiKey, existingChoices.length]);
  const optionsReady = noCredentialRequired || !canAttachExisting || !credentialOptions.isLoading;
  const activeMethod =
    method && methods.some((available) => available.id === method)
      ? method
      : (methods[0]?.id ?? null);
  const isSingleMethod = methods.length === 1;

  useEffect(() => {
    if (!optionsReady || bodyRef.current?.contains(document.activeElement)) return;
    bodyRef.current?.querySelector<HTMLElement>("[data-autofocus]")?.focus();
  }, [optionsReady]);

  const handleMethodKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    const currentIndex = Math.max(
      methods.findIndex((available) => available.id === activeMethod),
      0,
    );
    const offset = event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 1;
    const next = methods[(currentIndex + offset + methods.length) % methods.length];
    if (next) {
      selectMethod(next.id);
      bodyRef.current?.querySelector<HTMLElement>(`[data-mode="${next.id}"]`)?.focus();
    }
  };

  useEffect(() => {
    if (noCredentialRequired) {
      setFields([]);
      return;
    }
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
    noCredentialRequired,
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
    if (noCredentialRequired) return;
    if (missingField) {
      setFieldError(missingField.name);
      return;
    }
    const data = isCustomTool
      ? toCustomApiToolData(connector.authenticationType, values)
      : Object.fromEntries(fields.map((field) => [field.name, values[field.name]?.trim() ?? ""]));
    if (!data) {
      setError("This tool does not need a credential.");
      return;
    }
    setIsBusy("key");
    setError(null);
    try {
      await onKeyConnect(name.trim(), data);
      onClose();
    } catch (connectError) {
      setError(connectError instanceof Error ? connectError.message : String(connectError));
      setIsBusy(null);
    }
  };

  const attachExisting = async () => {
    if (!selectedCredentialId) {
      setError("Select a credential.");
      return;
    }
    setIsBusy("existing");
    setError(null);
    try {
      await onAttachCredential(selectedCredentialId);
      onClose();
    } catch (attachError) {
      setError(attachError instanceof Error ? attachError.message : String(attachError));
      setIsBusy(null);
    }
  };

  const selectMethod = (next: ConnectMethod) => {
    setMethod(next);
    setError(null);
    setFieldError(null);
  };

  const busyLabel =
    isBusy === "existing" ? "Attaching…" : isBusy === "oauth" ? "Connecting…" : "Saving…";
  const footerPrimary =
    activeMethod === "existing"
      ? {
          label: "Attach",
          onClick: attachExisting,
          isBusy: isBusy === "existing",
          disabled: isBusy !== null || !selectedCredentialId,
        }
      : activeMethod === "oauth"
        ? {
            label: `Connect with ${connector.name}`,
            onClick: startOAuth,
            isBusy: isBusy === "oauth",
            disabled: isBusy !== null,
          }
        : activeMethod === "key"
          ? {
              label: "Save and connect",
              onClick: saveKey,
              isBusy: isBusy === "key",
              disabled: isBusy !== null || isLoading || !name.trim(),
            }
          : null;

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
          backdropPaddingClassName="dark:p-1.5"
        />
      }
      eyebrow="Connect"
      title={connector.name}
      footer={
        <>
          {error ? (
            <StatusLine tone="error">{error}</StatusLine>
          ) : isBusy ? (
            <StatusLine tone="pending">{busyLabel}</StatusLine>
          ) : noCredentialRequired ? (
            <StatusLine tone="idle">This tool needs no credential.</StatusLine>
          ) : (
            <StatusLine tone="idle">Only you can see or use this credential.</StatusLine>
          )}
          <div className="ml-auto flex shrink-0 items-center gap-2">
            <CardDialogButton onClick={onClose} disabled={isBusy !== null}>
              {noCredentialRequired ? "Close" : "Cancel"}
            </CardDialogButton>
            {footerPrimary && (
              <CardDialogButton
                variant="primary"
                onClick={() => void footerPrimary.onClick()}
                isBusy={footerPrimary.isBusy}
                disabled={footerPrimary.disabled}
                data-autofocus={(isSingleMethod && activeMethod === "oauth") || undefined}
              >
                {footerPrimary.label}
              </CardDialogButton>
            )}
          </div>
        </>
      }
    >
      <div
        ref={bodyRef}
        {...(isBusy !== null ? { inert: "" } : {})}
        aria-busy={isBusy !== null}
        className="space-y-4"
      >
        {!optionsReady ? (
          <div className="grid grid-cols-2 gap-3" aria-hidden="true">
            {[0, 1].map((index) => (
              <div
                key={index}
                className="h-[104px] animate-pulse rounded-md border border-line bg-sunken"
              />
            ))}
          </div>
        ) : (
          <>
            {methods.length > 1 && (
              <div
                role="radiogroup"
                aria-label="Connection method"
                onKeyDown={handleMethodKeyDown}
                className={cn("grid gap-3", methods.length > 2 ? "grid-cols-3" : "grid-cols-2")}
              >
                {methods.map((available) => {
                  const isChecked = activeMethod === available.id;
                  const Icon = METHOD_ICONS[available.id];
                  return (
                    <button
                      key={available.id}
                      type="button"
                      role="radio"
                      aria-checked={isChecked}
                      tabIndex={isChecked ? 0 : -1}
                      data-mode={available.id}
                      data-autofocus={isChecked || undefined}
                      onClick={() => selectMethod(available.id)}
                      disabled={isBusy !== null}
                      className={cn(
                        OPTION_CARD,
                        OPTION_CARD_FOCUS,
                        "flex flex-col gap-3 p-4 text-left",
                        isChecked ? OPTION_CARD_SELECTED : OPTION_CARD_IDLE,
                      )}
                    >
                      <span className="flex items-center justify-between">
                        <span
                          className={cn(
                            "grid size-9 place-items-center rounded-md bg-sunken text-ink-2 ring-1 ring-line",
                            isChecked && "text-primary-text",
                          )}
                        >
                          <Icon className="size-[18px]" />
                        </span>
                        <span
                          className={cn(
                            "grid size-[18px] place-items-center rounded-full transition-colors duration-200",
                            isChecked
                              ? "bg-focus"
                              : "bg-surface ring-[1.5px] ring-inset ring-line-field",
                          )}
                        >
                          <motion.span
                            initial={false}
                            animate={{ scale: isChecked ? 1 : 0 }}
                            transition={{ type: "spring", bounce: 0.5, duration: 0.3 }}
                            className="size-1.5 rounded-full bg-popover"
                          />
                        </span>
                      </span>
                      <span className="block text-[14px] font-semibold text-ink">
                        {available.title}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}

            {activeMethod === "existing" && (
              <FormField htmlFor={existingFieldId} label="Existing credential">
                <Select
                  value={selectedCredentialId}
                  onValueChange={(value) => {
                    setSelectedCredentialId(value);
                    setError(null);
                  }}
                  disabled={isBusy !== null}
                >
                  <SelectTrigger id={existingFieldId} data-autofocus={isSingleMethod || undefined}>
                    <SelectValue placeholder="Select a credential" />
                  </SelectTrigger>
                  <SelectContent>
                    {existingChoices.map((option) => (
                      <SelectItem
                        key={option.value}
                        value={option.value}
                        description={option.description}
                      >
                        {option.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </FormField>
            )}

            {activeMethod === "oauth" && (
              <p className="text-[12.5px] leading-5 text-muted-foreground">
                A browser window opens to {connector.name}. Your admin&apos;s OAuth app authorises
                the connection; only your consent links it to you.
              </p>
            )}

            {activeMethod === "key" && (
              <div className="space-y-3">
                <FormField
                  htmlFor={nameFieldId}
                  label="Credential name"
                  length={name.trim().length}
                  maxLength={255}
                >
                  <input
                    id={nameFieldId}
                    data-autofocus={isSingleMethod || undefined}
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
                      error={fieldError === field.name ? `${field.label} is required.` : undefined}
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
                          onChange={(event) => {
                            setValues((current) => ({
                              ...current,
                              [field.name]: event.target.value,
                            }));
                            setFieldError(null);
                          }}
                          className={getFieldTextareaClassName(false)}
                        />
                      ) : (
                        <input
                          id={fieldId}
                          type={field.type}
                          autoComplete="off"
                          value={values[field.name] ?? ""}
                          onChange={(event) => {
                            setValues((current) => ({
                              ...current,
                              [field.name]: event.target.value,
                            }));
                            setFieldError(null);
                          }}
                          className={getFieldInputClassName(false)}
                        />
                      )}
                    </FormField>
                  );
                })}
                {!isLoading && fields.length === 0 && !isCustomTool && (
                  <p className="text-[12.5px] text-muted-foreground">
                    This connector needs no extra sign-in details.
                  </p>
                )}
              </div>
            )}

            {!activeMethod &&
              (noCredentialRequired ? (
                <p className="text-[12.5px] leading-5 text-muted-foreground">
                  This tool does not need a credential. It is ready to use in Home chat.
                </p>
              ) : needsOAuthApp ? (
                <div className="flex items-start gap-2 rounded-lg border border-warn/40 bg-warn/5 px-3.5 py-3 text-[12.5px] leading-5 text-ink">
                  <WarningCircleIcon className="mt-0.5 size-4 shrink-0 text-warn" />
                  <p>Ask your admin to set up {connector.name} on Tenant admin → Credentials.</p>
                </div>
              ) : (
                <p className="text-[12.5px] text-muted-foreground">
                  This connector does not accept a credential yet.
                </p>
              ))}
          </>
        )}
        {canAttachExisting && credentialOptions.isError && (
          <div className="flex items-center gap-2 rounded-lg border border-warn/40 bg-warn/5 px-3.5 py-2.5 text-[12.5px] leading-5 text-ink">
            <WarningCircleIcon className="size-4 shrink-0 text-warn" />
            <p className="min-w-0 flex-1">Couldn&apos;t load your saved credentials.</p>
            <CardDialogButton
              onClick={() => void credentialOptions.refetch()}
              disabled={isBusy !== null}
            >
              Retry
            </CardDialogButton>
          </div>
        )}
        {canUseOAuth && (
          <p className="flex items-center gap-1.5 text-[11.5px] leading-5 text-muted-foreground">
            <InfoIcon className="size-3.5 shrink-0" />
            Google Workspace apps set to Internal only allow accounts in that workspace; External
            apps show Google&apos;s warning and are capped at 100 users.
          </p>
        )}
      </div>
    </CardDialog>
  );
};
