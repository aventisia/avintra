import { QueryClient } from "@tanstack/react-query";

import { type ConfigureEnvironment } from "@/stores/environment-store";

import { DATA_QUERY_KEY, DETAIL_DATA_QUERY_KEY } from "../constants";
import { type SkillScope } from "../contexts/skill-scope.context";

/**
 * Query key for the space-scope merged personal and shared skills list.
 */
export const getSkillListQueryKey = (space: string, env: ConfigureEnvironment) => [
  ...DATA_QUERY_KEY,
  space,
  env,
];

/**
 * Query key for the effective library catalog, scoped by page and environment.
 */
export const getSkillLibraryQueryKey = (
  scope: SkillScope,
  space: string,
  env: ConfigureEnvironment,
) => [...DATA_QUERY_KEY, "PLATFORM", scope, space, env];

/**
 * Query key for the platform and current tenant skill folders.
 */
export const getSkillFoldersQueryKey = () => [...DATA_QUERY_KEY, "folders"];

/**
 * Invalidates the skill detail subtree and the skills list after a skill mutation.
 */
export const invalidateSkillQueries = (queryClient: QueryClient, skillId: string) => {
  void queryClient.invalidateQueries({ queryKey: [...DETAIL_DATA_QUERY_KEY, skillId] });
  void queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
};
