// @vitest-environment jsdom
import type { DragEvent } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useSkillDragStore } from "../../stores/skill-drag.store";
import { MovableSkill } from "../../types/movable-skill.type";
import { getSkillDropHandlers } from "../skill-drag.util";
import { canSkillUseFolder } from "../skill-folder.util";

const SKILL_DRAG_MIME_TYPE = "application/x-avplatform-skill";

const globalPlatformSkill: MovableSkill = {
  id: "platform-skill",
  name: "Global Platform Skill",
  folderId: null,
  isGlobalPlatformSkill: true,
};

const makeDropEvent = (skill: MovableSkill) => ({
  dataTransfer: {
    types: [SKILL_DRAG_MIME_TYPE],
    getData: (type: string) => (type === SKILL_DRAG_MIME_TYPE ? JSON.stringify(skill) : ""),
    dropEffect: "",
  },
  preventDefault: vi.fn(),
  currentTarget: { dataset: {} as Record<string, string> },
  relatedTarget: null,
});

afterEach(() => {
  useSkillDragStore.setState({ draggedSkill: null });
  vi.useRealTimers();
});

describe("skill drag drop", () => {
  it("rejects a global platform skill dropped on a tenant folder", () => {
    useSkillDragStore.setState({ draggedSkill: globalPlatformSkill });
    const onDropSkill = vi.fn();
    const handlers = getSkillDropHandlers(onDropSkill, (skill) =>
      canSkillUseFolder({ isGlobal: false }, skill.isGlobalPlatformSkill),
    );
    const event = makeDropEvent(globalPlatformSkill);

    handlers.onDrop(event as unknown as DragEvent<HTMLElement>);

    expect(event.preventDefault).not.toHaveBeenCalled();
    expect(onDropSkill).not.toHaveBeenCalled();
  });

  it("accepts a global platform skill dropped on a global folder", () => {
    vi.useFakeTimers();
    useSkillDragStore.setState({ draggedSkill: globalPlatformSkill });
    const onDropSkill = vi.fn();
    const handlers = getSkillDropHandlers(onDropSkill, (skill) =>
      canSkillUseFolder({ isGlobal: true }, skill.isGlobalPlatformSkill),
    );
    const event = makeDropEvent(globalPlatformSkill);

    handlers.onDrop(event as unknown as DragEvent<HTMLElement>);

    expect(event.preventDefault).toHaveBeenCalled();
    expect(onDropSkill).toHaveBeenCalledWith(globalPlatformSkill);
    vi.runAllTimers();
    expect(useSkillDragStore.getState().draggedSkill).toBeNull();
  });
});
