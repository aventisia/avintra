import { toast } from "@avplatform/ui/sonner";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useShallow } from "zustand/react/shallow";

import { updateSubscription } from "../apis/tenant-subscription-apis.ee";
import { useUpgradePlanDialogStore } from "../store/overview/upgrade-plan-dialog.store.ee";

export const useScheduleFrequencyChangeMutation = () => {
  const queryClient = useQueryClient();
  const { resetToDefault } = useUpgradePlanDialogStore(
    useShallow((state) => ({
      resetToDefault: state.resetToDefault,
    })),
  );

  const { mutate: scheduleFrequencyChangeMutation, isPending } = useMutation({
    mutationFn: updateSubscription,

    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["CURRENT_PLAN"] });
      resetToDefault();
      toast.success("Billing frequency change scheduled");
    },

    onError: (error) => {
      toast.error(error.toString());
    },
  });

  return { scheduleFrequencyChangeMutation, isPending };
};
