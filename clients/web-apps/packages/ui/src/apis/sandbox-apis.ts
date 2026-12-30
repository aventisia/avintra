import { axiosInstance } from "@/ui/lib/axios-instance";

const llmPipelineApiPath = import.meta.env.VITE_LLMPIPELINE_API_PATH as string | undefined;

/**
 * Whether this deployment runs code in the sandbox: a Commercial edition with the sandbox switched on.
 */
const getSandboxAvailability = () => {
  if (!llmPipelineApiPath) {
    return Promise.resolve(false);
  }

  return axiosInstance
    .get<{ available: boolean }>(`${llmPipelineApiPath}/automations/availability`)
    .then((res) => res.data.available);
};

export { getSandboxAvailability };
