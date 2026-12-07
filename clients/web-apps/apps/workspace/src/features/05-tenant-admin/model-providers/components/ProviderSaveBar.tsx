import { Button } from "@avplatform/ui/buttons";
import { MetaLine } from "@avplatform/ui/meta-line";

type ProviderSaveBarProps = {
  isDirty: boolean;
  isSaving: boolean;
  canSave: boolean;
  /** Model counts to summarise; left out until a credential is chosen. */
  summary?: { enabledCount: number; availableCount?: number };
  onSave: () => void;
};

/** The provider page's bar pinned to the bottom edge: unsaved state, model counts, and the Save action. */
export const ProviderSaveBar = ({
  isDirty,
  isSaving,
  canSave,
  summary,
  onSave,
}: ProviderSaveBarProps) => (
  <div className="sticky bottom-0 z-10 -mx-3 flex items-center justify-between gap-4 border-t border-line bg-bg px-3 py-3 md:-mx-7 md:px-7">
    <div className="flex min-w-0 items-center gap-3 text-[13px]">
      {isDirty && (
        <span className="inline-flex shrink-0 items-center gap-1.5 font-medium text-ink">
          <span aria-hidden="true" className="size-1.5 rounded-full bg-warn" />
          Unsaved changes
        </span>
      )}
      {summary && (
        <MetaLine
          className="text-muted-foreground"
          items={[
            `${summary.enabledCount} enabled`,
            summary.availableCount !== undefined && `${summary.availableCount} available`,
          ]}
        />
      )}
    </div>
    <div className="flex shrink-0 items-center gap-2">
      <Button onClick={onSave} disabled={!isDirty || !canSave || isSaving} aria-busy={isSaving}>
        {isSaving ? "Saving..." : "Save changes"}
      </Button>
    </div>
  </div>
);
