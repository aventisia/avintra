import { PrimaryCategoryType } from "../types/primary-category-type";

const SANDBOX_ACTION_NAMES = new Set(["RunSandboxPythonNode"]);

/** Drops the actions that need the code sandbox where it cannot run, and any category left empty. */
export function filterSandboxActions(
  categories: PrimaryCategoryType[],
  isSandboxAvailable: boolean,
): PrimaryCategoryType[] {
  if (isSandboxAvailable) return categories;

  return categories.map((primary) => ({
    ...primary,
    actionCategories: primary.actionCategories
      .map((category) => ({
        ...category,
        actions: category.actions?.filter((action) => !SANDBOX_ACTION_NAMES.has(action.name)),
      }))
      .filter((category) => category.actions?.length),
  }));
}
