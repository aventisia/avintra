import { toast } from "@avplatform/ui/sonner";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { cancelFrequencyChange } from "../apis/tenant-subscription-apis.ee";

export const useCancelFrequencyChangeMutation = () => {
  const queryClient = useQueryClient();

  const { mutate: cancelFrequencyChangeMutation, isPending } = useMutation({
    mutationFn: (subscriptionId: string) => cancelFrequencyChange({ subscriptionId }),

    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["CURRENT_PLAN"] });
      toast.success("Scheduled frequency change cancelled");
    },

    onError: (error) => {
      toast.error(error.toString());
    },
  });

  return { cancelFrequencyChangeMutation, isPending };
};
