import { type ReactNode } from "react";

const SETTING_LABEL_CLASS = "block text-[13px] font-semibold text-ink";

type SettingsRowProps = {
  label: string;
  htmlFor?: string;
  hint: ReactNode;
  children: ReactNode;
};

/** A settings form row with a label and hint beside its control. */
export const SettingsRow = ({ label, htmlFor, hint, children }: SettingsRowProps) => (
  <div className="flex flex-col gap-3 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
    <div className="min-w-0">
      {htmlFor ? (
        <label htmlFor={htmlFor} className={SETTING_LABEL_CLASS}>
          {label}
        </label>
      ) : (
        <p className={SETTING_LABEL_CLASS}>{label}</p>
      )}
      <p className="mt-0.5 text-hint text-muted-foreground">{hint}</p>
    </div>
    <div className="shrink-0">{children}</div>
  </div>
);
