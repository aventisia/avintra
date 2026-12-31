import { getConnectorDisplayName } from "@avplatform/ui/connector-display-name";
import {
  OPTION_CARD,
  OPTION_CARD_FOCUS,
  OPTION_CARD_IDLE,
  OPTION_CARD_SELECTED,
  cn,
  getFieldInputClassName,
  getFieldTextareaClassName,
} from "@avplatform/ui/lib";
import { InfoIcon, KeyIcon, PlugsConnectedIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { motion } from "motion/react";
import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FormField } from "@/components/card-dialog/FormField";
import { StatusLine } from "@/components/card-dialog/StatusLine";

import {
  type ConnectorCredentialFieldDto,
  type ConnectorToolDto,
} from "../../dtos/connector-tool.dto";
import {
  connectorNeedsCredential,
  isKeyAuthMethod,
  isKeyConnector,
} from "../../utils/connector-readiness.util";
import { ToolIcon } from "../ToolIcon";

type ConnectorConnectDialogProps = {
  connector: ConnectorToolDto;
  onOAuthConnect: () => Promise<void>;
  onKeyConnect: (data: Record<string, unknown>) => Promise<void>;
  onNoCredentialConnect: () => Promise<void>;
  onClose: () => void;
};

type ConnectMethod = "oauth" | "key";

type FieldSpec = {
  name: string;
  label: string;
  type: "text" | "password" | "textarea";
  required: boolean;
  description?: string;
  defaultValue: string;
};

const toFieldSpec = (field: ConnectorCredentialFieldDto): FieldSpec => ({
  name: field.name,
  label: field.label || field.name,
  type: field.type === "password" ? "password" : field.type === "textarea" ? "textarea" : "text",
  required: Boolean(field.required),
  description: field.description ?? undefined,
  defaultValue: field.defaultValue ?? "",
});

const METHOD_ICONS = { oauth: PlugsConnectedIcon, key: KeyIcon } as const;

/**
 * Connects a catalog entry through one server-owned OAuth or key flow.
 */
export const ConnectorConnectDialog = ({
  connector,
  onOAuthConnect,
  onKeyConnect,
  onNoCredentialConnect,
  onClose,
}: ConnectorConnectDialogProps) => {
  const displayName = getConnectorDisplayName(connector.name, connector.type);
  const fieldId = useId();
  const bodyRef = useRef<HTMLDivElement>(null);
  const noCredentialRequired = !connectorNeedsCredential(connector);
  const fields = useMemo(
    () => (noCredentialRequired ? [] : (connector.credentialFields ?? []).map(toFieldSpec)),
    [connector.credentialFields, noCredentialRequired],
  );
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(fields.map((field) => [field.name, field.defaultValue])),
  );
  const [isBusy, setIsBusy] = useState<ConnectMethod | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [method, setMethod] = useState<ConnectMethod | undefined>(undefined);

  const isKeyConnection = isKeyConnector(connector);
  const prefersKeyMethod = connector.supportsApiKey && isKeyAuthMethod(connector.authMethod);
  const canUseOAuth = connector.supportsOAuth && connector.tenantOAuthAppConfigured;
  const needsOAuthApp = connector.supportsOAuth && !connector.supportsApiKey;

  const methods = useMemo(() => {
    const available: { id: ConnectMethod; title: string }[] = [];
    if (canUseOAuth) {
      available.push({ id: "oauth", title: "Sign in" });
    }
    if (connector.supportsApiKey) {
      available.push({ id: "key", title: "API key" });
    }
    return available;
  }, [canUseOAuth, connector.supportsApiKey]);
  const preferredMethod: ConnectMethod | undefined = prefersKeyMethod
    ? "key"
    : canUseOAuth
      ? "oauth"
      : connector.supportsApiKey
        ? "key"
        : undefined;
  const activeMethod =
    method && methods.some((available) => available.id === method)
      ? method
      : (methods.find((available) => available.id === preferredMethod)?.id ??
        methods[0]?.id ??
        null);
  const isSingleMethod = methods.length === 1;

  useEffect(() => {
    if (bodyRef.current?.contains(document.activeElement)) return;
    bodyRef.current?.querySelector<HTMLElement>("[data-autofocus]")?.focus();
  }, []);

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
    if (fields.length === 0) {
      setError("This connector does not accept a key.");
      return;
    }
    if (missingField) {
      setFieldError(missingField.name);
      return;
    }
    const data = Object.fromEntries(
      fields.map((field) => [field.name, values[field.name]?.trim() ?? ""]),
    );
    setIsBusy("key");
    setError(null);
    try {
      await onKeyConnect(data);
      onClose();
    } catch (connectError) {
      setError(connectError instanceof Error ? connectError.message : String(connectError));
      setIsBusy(null);
    }
  };

  const connectWithoutCredential = async () => {
    setIsBusy("key");
    setError(null);
    try {
      await onNoCredentialConnect();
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

  const busyLabel = isBusy === "oauth" ? "Connecting…" : "Saving…";
  const footerPrimary = noCredentialRequired
    ? {
        label: "Connect",
        onClick: connectWithoutCredential,
        isBusy: isBusy === "key",
        disabled: isBusy !== null,
      }
    : activeMethod === "oauth"
      ? {
          label: `Connect with ${displayName}`,
          onClick: startOAuth,
          isBusy: isBusy === "oauth",
          disabled: isBusy !== null,
        }
      : activeMethod === "key"
        ? {
            label: isKeyConnection ? "Replace key" : "Connect",
            onClick: saveKey,
            isBusy: isBusy === "key",
            disabled: isBusy !== null,
          }
        : null;
  const eyebrow =
    activeMethod === "key" && isKeyConnection
      ? "Replace key"
      : connector.connectionState === "Connected"
        ? "Change connection"
        : "Connect";
  const focusFirstField = isSingleMethod && activeMethod === "key";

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
      eyebrow={eyebrow}
      title={displayName}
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

          {activeMethod === "oauth" && (
            <p className="text-[12.5px] leading-5 text-muted-foreground">
              A browser window opens to {displayName}. Your admin&apos;s OAuth app authorises the
              connection; only your consent links it to you.
            </p>
          )}

          {activeMethod === "key" && (
            <div className="space-y-3">
              {isKeyConnection && (
                <p className="text-[12.5px] leading-5 text-muted-foreground">
                  Enter a new key to replace the current one.
                </p>
              )}
              {fields.map((field, index) => {
                const inputId = `${fieldId}-${field.name}`;
                return (
                  <FormField
                    key={field.name}
                    htmlFor={inputId}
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
                        id={inputId}
                        value={values[field.name] ?? ""}
                        data-autofocus={(focusFirstField && index === 0) || undefined}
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
                        id={inputId}
                        type={field.type}
                        autoComplete="off"
                        value={values[field.name] ?? ""}
                        data-autofocus={(focusFirstField && index === 0) || undefined}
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
              {fields.length === 0 && (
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
            ) : connector.connectionState === "Unsupported" ? (
              <p className="text-[12.5px] leading-5 text-muted-foreground">
                This provider is not available for personal connections yet.
              </p>
            ) : needsOAuthApp ? (
              <div className="flex items-start gap-2 rounded-lg border border-warn/40 bg-warn/5 px-3.5 py-3 text-[12.5px] leading-5 text-ink">
                <WarningCircleIcon className="mt-0.5 size-4 shrink-0 text-warn" />
                <p>Ask your admin to set up {displayName} on Tenant admin → Credentials.</p>
              </div>
            ) : (
              <p className="text-[12.5px] text-muted-foreground">
                This connector does not accept a credential yet.
              </p>
            ))}
        </>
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
