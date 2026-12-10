import { useMutation } from "@tanstack/react-query";

import { previewSkillFromGitHub } from "../apis/skill-registry.apis";
import { PreviewSkillFromGitHubDto } from "../dtos/preview-skill-from-github.dto";

/**
 * Custom hook for previewing a skill from a public GitHub location without creating it.
 */
export const usePreviewSkillFromGitHub = () => {
  const mutation = useMutation({
    mutationFn: (previewDto: PreviewSkillFromGitHubDto) => previewSkillFromGitHub(previewDto),
  });

  return mutation;
};
