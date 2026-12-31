import type { DragEvent } from "react";

import { useSkillDragStore } from "../stores/skill-drag.store";
import { MovableSkill } from "../types/movable-skill.type";

const SKILL_DRAG_MIME_TYPE = "application/x-avplatform-skill";

const hasSkillDragData = (event: DragEvent<HTMLElement>) =>
  Array.from(event.dataTransfer.types).includes(SKILL_DRAG_MIME_TYPE);

const readSkillDragData = (event: DragEvent<HTMLElement>): MovableSkill | null => {
  try {
    const parsed = JSON.parse(event.dataTransfer.getData(SKILL_DRAG_MIME_TYPE)) as MovableSkill;
    return parsed?.id ? parsed : null;
  } catch {
    return null;
  }
};

const announceDraggedSkill = (skill: MovableSkill | null) => {
  // IMPORTANT NOTE: Chrome cancels a drag when the page re-renders during dragstart, so the store update waits a tick.
  setTimeout(() => useSkillDragStore.getState().setDraggedSkill(skill));
};

/**
 * Props that make a skill card draggable, or nothing when the user cannot move it.
 */
export const getSkillDragProps = (skill: MovableSkill, canMove: boolean) => {
  if (!canMove) return {};

  return {
    draggable: true,
    onDragStart: (event: DragEvent<HTMLElement>) => {
      event.dataTransfer.setData(SKILL_DRAG_MIME_TYPE, JSON.stringify(skill));
      event.dataTransfer.effectAllowed = "move";
      announceDraggedSkill(skill);
    },
    onDragEnd: () => announceDraggedSkill(null),
  };
};

/**
 * Handlers that make an element accept dragged skills only; links, files and text are ignored.
 * The hover highlight is exposed through the `data-drop-active` attribute.
 */
export const getSkillDropHandlers = (
  onDropSkill: (skill: MovableSkill) => void,
  canAccept: (skill: MovableSkill) => boolean = () => true,
) => {
  const isAcceptedDrag = (event: DragEvent<HTMLElement>) => {
    const draggedSkill = useSkillDragStore.getState().draggedSkill;
    return hasSkillDragData(event) && (!draggedSkill || canAccept(draggedSkill));
  };

  return {
    onDragOver: (event: DragEvent<HTMLElement>) => {
      if (!isAcceptedDrag(event)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      event.currentTarget.dataset.dropActive = "true";
    },
    onDragLeave: (event: DragEvent<HTMLElement>) => {
      if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
      delete event.currentTarget.dataset.dropActive;
    },
    onDrop: (event: DragEvent<HTMLElement>) => {
      if (!isAcceptedDrag(event)) return;
      event.preventDefault();
      delete event.currentTarget.dataset.dropActive;
      announceDraggedSkill(null);

      const draggedSkill = readSkillDragData(event);
      if (draggedSkill && canAccept(draggedSkill)) onDropSkill(draggedSkill);
    },
  };
};
