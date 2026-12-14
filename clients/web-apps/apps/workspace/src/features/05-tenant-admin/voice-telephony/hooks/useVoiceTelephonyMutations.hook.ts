import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  connectTelephonyPhoneNumber,
  createTelephonyPhoneNumber,
  deleteTelephonyPhoneNumber,
  updateTelephonyPhoneNumber,
  updateTenantTelephonySetting,
} from "../apis/voice-telephony.apis";
import {
  TELEPHONY_PHONE_NUMBERS_QUERY_KEY,
  TENANT_TELEPHONY_SETTING_QUERY_KEY,
} from "../constants";
import type {
  InsertTelephonyPhoneNumberDto,
  UpdateTelephonyPhoneNumberDto,
} from "../dtos/telephony-phone-number.dto";
import type { UpdateTenantTelephonySettingDto } from "../dtos/update-tenant-telephony-setting.dto";

/**
 * Exposes the tenant telephony settings and phone number mutations.
 */
export const useVoiceTelephonyMutations = () => {
  const queryClient = useQueryClient();

  const showSuccess = (message: string | undefined) => {
    if (message) toast.success(message, { className: "sonner-toaster-sm" });
  };

  const showError = (error: unknown) => {
    toast.error(getMutationErrorMessage(error));
  };

  const updateSettings = useMutation({
    mutationFn: (updateTenantTelephonySettingDto: UpdateTenantTelephonySettingDto) =>
      updateTenantTelephonySetting(updateTenantTelephonySettingDto),
    onSuccess: (response) => {
      showSuccess(response.message);
      void queryClient.invalidateQueries({ queryKey: TENANT_TELEPHONY_SETTING_QUERY_KEY });
    },
    onError: showError,
  });

  const createNumber = useMutation({
    mutationFn: (insertTelephonyPhoneNumberDto: InsertTelephonyPhoneNumberDto) =>
      createTelephonyPhoneNumber(insertTelephonyPhoneNumberDto),
    onSuccess: (response) => {
      showSuccess(response.message);
      void queryClient.invalidateQueries({ queryKey: TELEPHONY_PHONE_NUMBERS_QUERY_KEY });
    },
    onError: showError,
  });

  const updateNumber = useMutation({
    mutationFn: (updateTelephonyPhoneNumberDto: UpdateTelephonyPhoneNumberDto) =>
      updateTelephonyPhoneNumber(updateTelephonyPhoneNumberDto),
    onSuccess: (response) => {
      showSuccess(response.message);
      void queryClient.invalidateQueries({ queryKey: TELEPHONY_PHONE_NUMBERS_QUERY_KEY });
    },
    onError: showError,
  });

  const deleteNumber = useMutation({
    mutationFn: deleteTelephonyPhoneNumber,
    onSuccess: (response) => {
      showSuccess(response.message);
      void queryClient.invalidateQueries({ queryKey: TELEPHONY_PHONE_NUMBERS_QUERY_KEY });
    },
    onError: showError,
  });

  const connectNumber = useMutation({
    mutationFn: connectTelephonyPhoneNumber,
    onSuccess: (response) => {
      showSuccess(response.message);
      void queryClient.invalidateQueries({ queryKey: TELEPHONY_PHONE_NUMBERS_QUERY_KEY });
    },
    onError: showError,
  });

  return {
    updateSettings: updateSettings.mutateAsync,
    isUpdatingSettings: updateSettings.isPending,
    createNumber: createNumber.mutateAsync,
    isCreatingNumber: createNumber.isPending,
    updateNumber: updateNumber.mutateAsync,
    isUpdatingNumber: updateNumber.isPending,
    deleteNumber: deleteNumber.mutate,
    isDeletingNumber: deleteNumber.isPending,
    connectNumber: connectNumber.mutate,
    isConnectingNumber: connectNumber.isPending,
  };
};
