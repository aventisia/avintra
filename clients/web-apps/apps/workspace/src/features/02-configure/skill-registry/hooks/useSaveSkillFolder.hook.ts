import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  createPlatformSkillFolder,
  createSkillFolder,
  updatePlatformSkillFolder,
  updateSkillFolder,
} from "../apis/skill-folders-table.apis";
import { DATA_QUERY_KEY } from "../constants";

type SaveSkillFolderVariables = {
  /** Existing folder id, or nothing to create a folder. */
  id?: string;
  name: string;
  description?: string;
  color?: string;
  /** Platform folders use the super-admin endpoints; tenant folders use the tenant endpoints. */
  isPlatform: boolean;
};

/**
 * Creates or updates a skill folder and refreshes folders and skills (a platform rename may
 * merge tenant folders and move their skills).
 */
export const useSaveSkillFolder = () => {
  const queryClient = useQueryClient();

  const { mutateAsync, isPending } = useMutation({
    mutationFn: ({ id, name, description, color, isPlatform }: SaveSkillFolderVariables) => {
      const payload = { name, description, color };
      if (id) {
        const updateDto = { id, ...payload };
        return isPlatform ? updatePlatformSkillFolder(updateDto) : updateSkillFolder(updateDto);
      }
      return isPlatform ? createPlatformSkillFolder(payload) : createSkillFolder(payload);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY }),
  });

  return { saveSkillFolder: mutateAsync, isSaving: isPending };
};
