import { useQuery } from "@tanstack/react-query";

import { getSandboxAvailability } from "@/ui/apis/sandbox-apis";

/**
 * Whether code can run in the sandbox here; false until known, so nothing is offered that may not work.
 */
const useSandboxAvailability = () => {
  const query = useQuery({
    queryKey: ["sandbox-availability"],
    queryFn: getSandboxAvailability,
    staleTime: Infinity,
  });

  return { isAvailable: query.data === true, isLoading: query.isLoading };
};

export { useSandboxAvailability };
