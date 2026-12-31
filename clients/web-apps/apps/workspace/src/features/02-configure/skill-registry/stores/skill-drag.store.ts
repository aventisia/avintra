import { create } from "zustand";

import { MovableSkill } from "../types/movable-skill.type";

type SkillDragState = {
  draggedSkill: MovableSkill | null;
  setDraggedSkill: (skill: MovableSkill | null) => void;
};

/**
 * The skill being dragged, so folder tiles can show that they accept it.
 */
export const useSkillDragStore = create<SkillDragState>((set) => ({
  draggedSkill: null,
  setDraggedSkill: (draggedSkill) => set({ draggedSkill }),
}));
