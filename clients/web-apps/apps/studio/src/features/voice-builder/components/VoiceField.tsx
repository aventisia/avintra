import type { ReactNode } from "react";

/** A labelled builder input with its inline error. */
export const VoiceField = ({
  id,
  label,
  error,
  children,
}: {
  id: string;
  label: string;
  error?: string;
  children: ReactNode;
}) => (
  <div className="space-y-1">
    <label htmlFor={id} className="block text-hint font-medium text-ink-2">
      {label}
    </label>
    {children}
    {error && (
      <p role="alert" className="text-hint text-bad">
        {error}
      </p>
    )}
  </div>
);
