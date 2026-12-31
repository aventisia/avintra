import { create } from "zustand";

import { SkillFolderDto } from "../dtos/skill-folder.dto";
import { MovableSkill } from "../types/movable-skill.type";

/**
 * The in-memory skill folder dialog (create, edit, delete or move).
 */
export type SkillFolderDialog =
  | { kind: "create" }
  | { kind: "edit"; folder: SkillFolderDto }
  | { kind: "delete"; folder: SkillFolderDto }
  | { kind: "move"; skill: MovableSkill };

type SkillFolderDialogState = {
  dialog: SkillFolderDialog | null;
  isOpen: boolean;
  openCount: number;
  preselectedCreateFolderId: string | null;
  setPreselectedCreateFolderId: (folderId: string | null) => void;
  openDialog: (dialog: SkillFolderDialog) => void;
  closeDialog: () => void;
};

/**
 * Open skill folder dialog (kept after closing for its exit animation) and the folder handed to
 * the next create-skill dialog.
 */
export const useSkillFolderDialogStore = create<SkillFolderDialogState>((set) => ({
  dialog: null,
  isOpen: false,
  openCount: 0,
  preselectedCreateFolderId: null,
  setPreselectedCreateFolderId: (preselectedCreateFolderId) => set({ preselectedCreateFolderId }),
  openDialog: (dialog) =>
    set((state) => ({ dialog, isOpen: true, openCount: state.openCount + 1 })),
  closeDialog: () => set({ isOpen: false }),
}));
