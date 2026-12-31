import { FolderGlyph } from "@avplatform/ui/folder-glyph";
import { cn } from "@avplatform/ui/lib";
import { MetaLine } from "@avplatform/ui/meta-line";
import { NotePencilIcon, TrashIcon } from "@phosphor-icons/react";

import { FolderMark } from "@/components/folder/FolderMark";
import { getFolderColor } from "@/utils/folder-color.util";
import { pluralize } from "@/utils/pluralize.util";

import { SkillFolderDto } from "../../dtos/skill-folder.dto";
import { useSkillFolderDialogStore } from "../../stores/skill-folder-dialog.store";

type SkillFolderHeroProps = {
  folder: SkillFolderDto;
  visibleSkillCount: number;
  canManage: boolean;
};

/**
 * Folder page banner: the folder's mark, name, description, count and Edit/Delete buttons.
 */
export const SkillFolderHero = ({ folder, visibleSkillCount, canManage }: SkillFolderHeroProps) => {
  const color = getFolderColor(folder);
  const openDialog = useSkillFolderDialogStore((state) => state.openDialog);

  return (
    <section className="relative isolate overflow-hidden rounded-lg bg-surface px-5 py-4 ring-1 ring-line">
      <FolderGlyph
        className={cn(
          "pointer-events-none absolute -bottom-12 right-24 -z-10 size-48 rotate-[-12deg] opacity-[0.08]",
          color.glyph,
        )}
      />
      <div className="flex items-start gap-4">
        <FolderMark color={color} size="xl" className="bg-surface" />
        <div className="min-w-0 flex-1 pt-0.5">
          <p className="font-mono text-label uppercase text-muted-foreground">Folder</p>
          <div className="flex min-w-0 items-center gap-2">
            <h2 className="truncate text-title text-ink">{folder.name}</h2>
            {folder.isGlobal && (
              <span className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex shrink-0 items-center justify-center text-ink-2 rounded-sm">
                Global
              </span>
            )}
          </div>
          {folder.description && (
            <p className="mt-0.5 line-clamp-2 max-w-3xl text-[13px] leading-5 text-ink-2">
              {folder.description}
            </p>
          )}
          <MetaLine
            className="mt-2 text-[12px] text-muted-foreground"
            items={[`${visibleSkillCount} ${pluralize(visibleSkillCount, "skill")}`]}
          />
        </div>
        {canManage && (
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => openDialog({ kind: "edit", folder })}
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-surface px-3 text-[12.5px] font-medium text-ink-2 ring-1 ring-line-strong outline-none transition hover:bg-hover hover:text-ink focus-visible:ring-2 focus-visible:ring-focus active:scale-[0.98]"
            >
              <NotePencilIcon className="size-3.5" />
              Edit
            </button>
            <button
              type="button"
              aria-label={`Delete ${folder.name}`}
              title="Delete"
              onClick={() => openDialog({ kind: "delete", folder })}
              className="grid size-8 place-items-center rounded-md text-muted-foreground outline-none transition hover:bg-bad/10 hover:text-bad focus-visible:ring-2 focus-visible:ring-focus"
            >
              <TrashIcon className="size-4" />
            </button>
          </div>
        )}
      </div>
    </section>
  );
};
