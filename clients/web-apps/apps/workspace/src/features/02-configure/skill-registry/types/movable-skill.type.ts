/**
 * Minimal skill data carried by drag and move-to-folder interactions.
 */
export type MovableSkill = {
  id: string;
  name: string;
  folderId: string | null;
  isGlobalPlatformSkill: boolean;
};
