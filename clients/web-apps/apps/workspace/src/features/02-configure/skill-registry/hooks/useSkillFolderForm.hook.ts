import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { folderZodSchema } from "@/constants/folder-zod-schema.constant";
import { findFolderColor, getFolderColor, getRandomFolderColor } from "@/utils/folder-color.util";

import { SkillFolderDto } from "../dtos/skill-folder.dto";

type FolderFormValues = z.infer<typeof folderZodSchema>;

/**
 * Form for creating a skill folder, or editing the given one, with a live check for names already
 * used in the scope. Platform scope checks platform folders only; tenant scope checks platform
 * folders and the tenant's own folders. A new folder starts with a random color.
 */
export const useSkillFolderForm = (
  folders: SkillFolderDto[],
  isPlatform: boolean,
  folder?: SkillFolderDto,
) => {
  const [initialColor] = useState(() => (folder ? getFolderColor(folder) : getRandomFolderColor()));
  const form = useForm<FolderFormValues>({
    resolver: zodResolver(folderZodSchema),
    mode: "onChange",
    defaultValues: {
      id: folder?.id ?? "",
      name: folder?.name ?? "",
      description: folder?.description ?? "",
      color: initialColor.key,
    },
  });

  const name = form.watch("name");
  const description = form.watch("description");
  const color = findFolderColor(form.watch("color")) ?? initialColor;
  const trimmedName = name.trim().toLowerCase();
  const isNameTaken =
    trimmedName !== "" &&
    folders.some(
      (candidate) =>
        candidate.id !== folder?.id &&
        (isPlatform ? candidate.isGlobal : true) &&
        candidate.name.trim().toLowerCase() === trimmedName,
    );

  return { form, name, description, color, isNameTaken };
};
