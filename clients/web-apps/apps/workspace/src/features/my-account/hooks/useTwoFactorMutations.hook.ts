import type { IHttpResponse } from "@avplatform/ui/dtos";
import { toast } from "@avplatform/ui/sonner";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  confirmTwoFactorSetup,
  sendTwoFactorEmailCode,
  sendTwoFactorSetupEmailCode,
  startTwoFactorReplacement,
  startTwoFactorSetup,
  turnOffTwoFactor,
} from "../apis/my-account-apis";
import { UN_QUERY_KEY_TWO_FACTOR_STATUS } from "../constants/constants";
import type { TwoFactorStatusDto } from "../dtos/two-factor-status.dto";

const FALLBACK_ERROR_MESSAGE = "Something went wrong. Please try again.";

const getErrorMessage = (error: unknown): string | null => {
  if (!error) return null;
  if (typeof error === "string") return error;
  return FALLBACK_ERROR_MESSAGE;
};

const useInvalidateTwoFactorStatus = () => {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: UN_QUERY_KEY_TWO_FACTOR_STATUS });
};

const useSetTwoFactorStatusCache = () => {
  const queryClient = useQueryClient();
  return (update: Partial<TwoFactorStatusDto>) => {
    queryClient.setQueryData<IHttpResponse<TwoFactorStatusDto>>(
      UN_QUERY_KEY_TWO_FACTOR_STATUS,
      (current) => (current?.data ? { ...current, data: { ...current.data, ...update } } : current),
    );
  };
};

const useStartTwoFactorSetup = () => {
  const { mutate, isPending, error, reset } = useMutation({
    mutationFn: startTwoFactorSetup,
  });

  return {
    startSetup: mutate,
    isStartSetupPending: isPending,
    setupError: getErrorMessage(error),
    resetSetupError: reset,
  };
};

const useSendTwoFactorSetupEmailCode = () => {
  const { mutate, isPending } = useMutation({
    mutationFn: sendTwoFactorSetupEmailCode,
    onError: (error) => {
      toast.error(getErrorMessage(error) ?? FALLBACK_ERROR_MESSAGE);
    },
  });

  return { sendSetupEmailCode: mutate, isSendingSetupEmailCode: isPending };
};

const useStartTwoFactorReplacement = () => {
  const { mutate, isPending, error, reset } = useMutation({
    mutationFn: startTwoFactorReplacement,
  });

  return {
    startReplacement: mutate,
    isReplacePending: isPending,
    replaceError: getErrorMessage(error),
    resetReplaceError: reset,
  };
};

const useConfirmTwoFactorSetup = () => {
  const invalidateStatus = useInvalidateTwoFactorStatus();
  const updateStatusCache = useSetTwoFactorStatusCache();
  const { mutate, isPending, error, reset } = useMutation({
    mutationFn: confirmTwoFactorSetup,
    onSuccess: ({ message }) => {
      updateStatusCache({ twoFactorEnabled: true, authenticatorEnrolled: true });
      void invalidateStatus();
      toast.success(message || "Authenticator enrolled", { className: "sonner-toaster-sm" });
    },
  });

  return {
    confirmSetup: mutate,
    isConfirmPending: isPending,
    confirmError: getErrorMessage(error),
    resetConfirmError: reset,
  };
};

const useSendTwoFactorEmailCode = () => {
  const { mutate, isPending } = useMutation({
    mutationFn: sendTwoFactorEmailCode,
    onError: (error) => {
      toast.error(getErrorMessage(error) ?? FALLBACK_ERROR_MESSAGE);
    },
  });

  return { sendEmailCode: mutate, isSendingEmailCode: isPending };
};

const useTurnOffTwoFactor = () => {
  const invalidateStatus = useInvalidateTwoFactorStatus();
  const updateStatusCache = useSetTwoFactorStatusCache();
  const { mutate, isPending, error, reset } = useMutation({
    mutationFn: turnOffTwoFactor,
    onSuccess: ({ message }) => {
      updateStatusCache({ twoFactorEnabled: false, authenticatorEnrolled: false });
      void invalidateStatus();
      toast.success(message || "Two-factor authentication turned off", {
        className: "sonner-toaster-sm",
      });
    },
  });

  return {
    turnOff: mutate,
    isTurnOffPending: isPending,
    turnOffError: getErrorMessage(error),
    resetTurnOffError: reset,
  };
};

export {
  useConfirmTwoFactorSetup,
  useSendTwoFactorEmailCode,
  useSendTwoFactorSetupEmailCode,
  useStartTwoFactorReplacement,
  useStartTwoFactorSetup,
  useTurnOffTwoFactor,
};
