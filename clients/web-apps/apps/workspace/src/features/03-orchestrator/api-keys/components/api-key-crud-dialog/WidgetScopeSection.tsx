import { Textarea } from "@avplatform/ui";
import { SelectField } from "@avplatform/ui/form";
import { Controller, useFormContext } from "react-hook-form";

import type { ApiKeyFormValues } from "../../constants/api-key-zod-schema";
import { useFetchPublishedVoiceAgents } from "../../hooks/useFetchPublishedVoiceAgents.hook";
import { formatWidgetOrigins, parseWidgetOrigins } from "../../utils/api-key-widget-scope.util";

/**
 * Agent scope and origin allowlist for a widget-enabled API key.
 */
export const WidgetScopeSection = () => {
  const { control, watch } = useFormContext<ApiKeyFormValues>();
  const { agents, isError, isLoading } = useFetchPublishedVoiceAgents();
  const enabled = watch("permissions.widgetSession");

  if (!enabled) return null;

  return (
    <div className="space-y-3 rounded-md bg-sunken/80 p-3 ring-1 ring-line">
      <div>
        <p className="text-[12.5px] font-semibold text-ink-2">Widget scope</p>
        <p className="text-[12px] text-muted-foreground">
          The widget answers for one published agent and only from the origins listed below.
        </p>
      </div>

      <SelectField
        name="flowId"
        label="Voice agent"
        isRequired
        selectOptions={agents.map((agent) => ({
          value: agent.refId,
          label: `${agent.name ?? "Untitled agent"} (v${agent.versionNumber})`,
        }))}
        placeholder={
          isLoading
            ? "Loading agents..."
            : isError
              ? "Could not load voice agents"
              : "Select a published voice agent"
        }
      />

      <Controller
        name="allowedOrigins"
        control={control}
        render={({ field, fieldState }) => (
          <div className="space-y-1.5">
            <label htmlFor="widget-origins" className="text-[12.5px] font-medium text-ink-2">
              Allowed origins
            </label>
            <Textarea
              id="widget-origins"
              value={formatWidgetOrigins(field.value)}
              placeholder={"https://example.com\nhttps://app.example.com"}
              rows={3}
              aria-invalid={Boolean(fieldState.error)}
              onChange={(event) => field.onChange(parseWidgetOrigins(event.target.value))}
            />
            <p className="text-[12px] text-muted-foreground">
              One bare origin per line, including the scheme and no path, for example
              https://example.com.
            </p>
            {fieldState.error?.message && (
              <p role="alert" className="text-[12px] text-destructive">
                {fieldState.error.message}
              </p>
            )}
          </div>
        )}
      />
    </div>
  );
};
