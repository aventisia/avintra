import { Checkbox, Input, Switch, Textarea } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { FieldHelpPopover } from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import {
  ChartBarIcon,
  ListMagnifyingGlassIcon,
  PlusIcon,
  SealCheckIcon,
  TrashIcon,
} from "@phosphor-icons/react";
import { type ReactNode, useId } from "react";
import { useFormContext, useWatch } from "react-hook-form";

import { ConfigFieldCount } from "@/features/dynamic-config-panel";
import { hasRedactionModel as hasModel } from "@/utils/voice-redaction/voice-redaction.util";

import {
  VOICE_ANALYSIS_FIELD_TYPE_LABELS,
  VOICE_ANALYSIS_LIMITS,
  VOICE_ANALYSIS_RESULTS,
  VOICE_FIELDS,
} from "../constants/voice-builder.constant";
import type {
  VoiceAnalysisField,
  VoiceAnalysisFieldType,
  VoiceAnalysisResult,
} from "../types/voice-builder.type";
import {
  getAnalysisFieldErrors,
  readAnalysisCriteria,
  readAnalysisFields,
  readAnalysisResults,
} from "../utils/voice-analysis.util";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceField } from "./VoiceField";
import { VoiceStage } from "./VoiceStage";
import { VoiceTabHeading } from "./VoiceTabHeading";

type VoiceAnalysisSectionProps = {
  /** Renders the analysis model picker with its pickers side by side. */
  renderModelField: (name: string) => ReactNode;
};

/** Analysis tab: what the AI reports about a call once it has ended. */
export const VoiceAnalysisSection = ({ renderModelField }: VoiceAnalysisSectionProps) => {
  const id = useId();
  const { setValue, formState } = useFormContext();
  const readOnly = formState.disabled;
  const [enabled, model, savedResults, savedCriteria, savedFields] = useWatch({
    name: [
      VOICE_FIELDS.analysisEnabled,
      VOICE_FIELDS.analysisModel,
      VOICE_FIELDS.analysisResults,
      VOICE_FIELDS.analysisCriteria,
      VOICE_FIELDS.analysisFields,
    ],
  });
  const isEnabled = enabled === true;
  const results = readAnalysisResults(savedResults);
  const criteria = readAnalysisCriteria(savedCriteria);
  const fields = readAnalysisFields(savedFields);
  const isModelReady = hasModel(model);
  const isEmpty = results.length + criteria.length + fields.length === 0;
  const isCriteriaReady = criteria.every(({ statement }) => statement.trim());
  const isFieldsReady = fields.every(
    (field) => Object.keys(getAnalysisFieldErrors(field, fields)).length === 0,
  );

  const write = (name: string, value: unknown) => {
    if (readOnly) return;
    setValue(name, value, { shouldDirty: true, shouldValidate: true });
  };
  const writeFields = (next: VoiceAnalysisField[]) => write(VOICE_FIELDS.analysisFields, next);

  const toggleResult = (result: VoiceAnalysisResult, isTicked: boolean) =>
    write(
      VOICE_FIELDS.analysisResults,
      isTicked ? [...results, result] : results.filter((ticked) => ticked !== result),
    );

  return (
    <VoiceBuilderSection
      id="analysis"
      intro={
        <div className="space-y-1">
          <VoiceTabHeading label="Analysis" title="What you learn from every call" />
          <p className="text-hint text-muted-foreground">
            An AI model reads the saved transcript after the call. Results show in Conversations.
          </p>
        </div>
      }
    >
      <ol aria-label="Analysis settings" className="pt-1">
        <VoiceStage
          Icon={ChartBarIcon}
          tone="magenta"
          role="Reports"
          title="Analyze calls when they end"
          description="Each analyzed call uses the model once and is charged like the agent's other AI requests."
          hasNext={isEnabled}
          mark={!isEnabled ? "idle" : isModelReady && !isEmpty ? "ready" : "todo"}
          aside={
            <Switch
              size="sm"
              checked={isEnabled}
              onCheckedChange={(checked) => write(VOICE_FIELDS.analysisEnabled, checked)}
              disabled={readOnly}
              aria-label="Analyze calls when they end"
            />
          }
        >
          <div className={cn("space-y-3", !isEnabled && "hidden")}>
            <div className="space-y-2">
              <span className="flex items-center gap-0.5 text-[13px]/[18px] font-medium text-ink">
                Analysis model
                <FieldHelpPopover content="The text model that reads the call. Leave the credential empty to use platform credentials." />
              </span>
              {renderModelField(VOICE_FIELDS.analysisModel)}
              {!isModelReady && (
                <p className="text-hint text-warn-foreground">
                  Pick a model; calls cannot be analyzed without one.
                </p>
              )}
            </div>

            <fieldset className="space-y-2">
              <legend className="text-[13px]/[18px] font-medium text-ink">Standard results</legend>
              <div className="grid gap-2 pt-1 sm:grid-cols-2">
                {Object.entries(VOICE_ANALYSIS_RESULTS).map(([key, { label, description }]) => {
                  const result = key as VoiceAnalysisResult;
                  return (
                    <label
                      key={result}
                      className={cn(
                        "flex items-start gap-2.5 rounded-md border border-line px-3 py-2",
                        readOnly ? "cursor-default" : "cursor-pointer hover:bg-hover",
                      )}
                    >
                      <Checkbox
                        className="mt-0.5"
                        checked={results.includes(result)}
                        onCheckedChange={(checked) => toggleResult(result, checked === true)}
                        disabled={readOnly}
                        aria-label={label}
                        aria-describedby={`${id}-${result}`}
                      />
                      <span className="min-w-0">
                        <span className="block text-[13px]/[18px] font-medium text-ink">
                          {label}
                        </span>
                        <span
                          id={`${id}-${result}`}
                          className="block text-hint text-muted-foreground"
                        >
                          {description}
                        </span>
                      </span>
                    </label>
                  );
                })}
              </div>
              {isEmpty && (
                <p className="text-hint text-warn-foreground">
                  Select a result, or add a success criterion or custom field.
                </p>
              )}
            </fieldset>
          </div>
        </VoiceStage>

        {isEnabled && (
          <>
            <VoiceStage
              Icon={SealCheckIcon}
              tone="teal"
              role="Judges"
              title="Success criteria"
              description="Statements judged Met, Not met or Unclear for every call, with a reason."
              hasNext
              mark={!criteria.length ? "idle" : isCriteriaReady ? "ready" : "todo"}
              aside={<ItemCount count={criteria.length} singular="criterion" plural="criteria" />}
            >
              <ItemList
                label="Success criteria"
                addLabel="Add criterion"
                items={criteria}
                onChange={(next) => write(VOICE_FIELDS.analysisCriteria, next)}
                createItem={(itemId) => ({ id: itemId, statement: "" })}
                disabled={readOnly}
                renderItem={(criterion, index, update) => (
                  <VoiceField
                    id={`${id}-criterion-${criterion.id}`}
                    label={`Criterion ${index + 1}`}
                    error={criterion.statement.trim() ? undefined : "Write a statement to judge."}
                  >
                    <Input
                      id={`${id}-criterion-${criterion.id}`}
                      fieldSize="sm"
                      value={criterion.statement}
                      maxLength={VOICE_ANALYSIS_LIMITS.maxStatementLength}
                      placeholder="The caller's order was found"
                      disabled={readOnly}
                      aria-invalid={!criterion.statement.trim()}
                      onChange={(event) => update({ ...criterion, statement: event.target.value })}
                    />
                  </VoiceField>
                )}
              />
            </VoiceStage>

            <VoiceStage
              Icon={ListMagnifyingGlassIcon}
              tone="magenta"
              role="Collects"
              title="Custom fields"
              description={
                'Values picked out of every call. A call that has no value shows "Not mentioned".'
              }
              mark={!fields.length ? "idle" : isFieldsReady ? "ready" : "todo"}
              aside={<ItemCount count={fields.length} singular="field" plural="fields" />}
            >
              <ItemList
                label="Custom fields"
                addLabel="Add field"
                items={fields}
                onChange={writeFields}
                createItem={(itemId): VoiceAnalysisField => ({
                  id: itemId,
                  name: "",
                  type: "text",
                  description: "",
                  options: [],
                })}
                disabled={readOnly}
                renderItem={(field, _index, update) => (
                  <AnalysisFieldEditor
                    field={field}
                    fields={fields}
                    onChange={update}
                    disabled={readOnly}
                  />
                )}
              />
            </VoiceStage>
          </>
        )}
      </ol>
    </VoiceBuilderSection>
  );
};

const ItemCount = ({
  count,
  singular,
  plural,
}: {
  count: number;
  singular: string;
  plural: string;
}) => (
  <ConfigFieldCount
    count={count}
    noun={count === 1 ? singular : plural}
    max={VOICE_ANALYSIS_LIMITS.maxItems}
    ariaLabel={`${count} of ${VOICE_ANALYSIS_LIMITS.maxItems} ${plural} added`}
  />
);

type ItemListProps<Item extends { id: string }> = {
  label: string;
  addLabel: string;
  items: Item[];
  onChange: (items: Item[]) => void;
  createItem: (id: string) => Item;
  renderItem: (item: Item, index: number, update: (item: Item) => void) => ReactNode;
  disabled?: boolean;
};

const ItemList = <Item extends { id: string }>({
  label,
  addLabel,
  items,
  onChange,
  createItem,
  renderItem,
  disabled,
}: ItemListProps<Item>) => {
  const isFull = items.length >= VOICE_ANALYSIS_LIMITS.maxItems;

  return (
    <div className="space-y-3">
      {items.length > 0 && (
        <ol aria-label={label} className="space-y-3">
          {items.map((item, index) => (
            <li
              key={item.id}
              className="flex items-start gap-2 rounded-md border border-line bg-sunken/40 p-3"
            >
              <div className="min-w-0 flex-1">
                {renderItem(item, index, (next) =>
                  onChange(items.map((current) => (current.id === item.id ? next : current))),
                )}
              </div>
              <Button
                type="button"
                variant="ghost"
                size="xs"
                aria-label={`Remove ${index + 1} from ${label.toLowerCase()}`}
                disabled={disabled}
                onClick={() => onChange(items.filter(({ id }) => id !== item.id))}
              >
                <TrashIcon aria-hidden="true" className="size-3.5" />
              </Button>
            </li>
          ))}
        </ol>
      )}
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={disabled || isFull}
        onClick={() => {
          if (disabled) return;
          onChange([...items, createItem(crypto.randomUUID())]);
        }}
      >
        <PlusIcon aria-hidden="true" className="size-4" />
        {addLabel}
      </Button>
    </div>
  );
};

type AnalysisFieldEditorProps = {
  field: VoiceAnalysisField;
  fields: VoiceAnalysisField[];
  onChange: (field: VoiceAnalysisField) => void;
  disabled?: boolean;
};

const AnalysisFieldEditor = ({ field, fields, onChange, disabled }: AnalysisFieldEditorProps) => {
  const id = useId();
  const errors = getAnalysisFieldErrors(field, fields);

  return (
    <div className="space-y-3">
      <div className="grid gap-2 sm:grid-cols-2">
        <VoiceField id={`${id}-name`} label="Name" error={errors.name}>
          <Input
            id={`${id}-name`}
            fieldSize="sm"
            value={field.name}
            maxLength={VOICE_ANALYSIS_LIMITS.maxNameLength}
            placeholder="Order number"
            disabled={disabled}
            aria-invalid={Boolean(errors.name)}
            onChange={(event) => onChange({ ...field, name: event.target.value })}
          />
        </VoiceField>
        <VoiceField id={`${id}-type`} label="Type">
          <Select
            value={field.type}
            onValueChange={(type) => {
              if (disabled) return;
              onChange({ ...field, type: type as VoiceAnalysisFieldType });
            }}
          >
            <SelectTrigger id={`${id}-type`} size="sm" aria-label="Field type" disabled={disabled}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(VOICE_ANALYSIS_FIELD_TYPE_LABELS).map(([type, label]) => (
                <SelectItem key={type} value={type}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </VoiceField>
      </div>
      <VoiceField id={`${id}-description`} label="What to look for" error={errors.description}>
        <Input
          id={`${id}-description`}
          fieldSize="sm"
          value={field.description}
          maxLength={VOICE_ANALYSIS_LIMITS.maxDescriptionLength}
          placeholder="The number of the order the caller asks about"
          disabled={disabled}
          aria-invalid={Boolean(errors.description)}
          onChange={(event) => onChange({ ...field, description: event.target.value })}
        />
      </VoiceField>
      {field.type === "list" && (
        <VoiceField id={`${id}-options`} label="Options, one per line" error={errors.options}>
          <Textarea
            id={`${id}-options`}
            size="sm"
            value={field.options.join("\n")}
            placeholder={"Shipping\nBilling\nReturns"}
            disabled={disabled}
            aria-invalid={Boolean(errors.options)}
            onChange={(event) => onChange({ ...field, options: event.target.value.split("\n") })}
          />
        </VoiceField>
      )}
    </div>
  );
};
