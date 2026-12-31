import { useShowAlertHandler } from "@avplatform/ui/hooks";
import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { archiveTenant, restoreTenant } from "../apis/tenants-table-apis.ee";
import { DATA_QUERY_KEY } from "../constants";

type TenantArchiveTarget = {
  id: string;
  name: string;
};

/**
 * Archive and Restore actions of a tenant, with a confirmation and a refresh of the tenants list.
 */
export const useTenantArchiveAction = () => {
  const queryClient = useQueryClient();
  const { showCustomAlertDialog } = useShowAlertHandler();

  const { mutate } = useMutation({
    mutationFn: ({ id, archive }: { id: string; archive: boolean }) =>
      archive ? archiveTenant(id) : restoreTenant(id),
    onSuccess: (httpResponse) => {
      queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
      toast.success(httpResponse.message, {
        className: "sonner-toaster-sm",
      });
    },
    onError: (error) => {
      toast.error(getMutationErrorMessage(error));
    },
  });

  const requestArchive = (tenant: TenantArchiveTarget) =>
    showCustomAlertDialog({
      title: `Archive ${tenant.name}?`,
      description:
        "This ends its users' active sessions and emails its Tenant Admins a 30-day deletion notice. Signing in within 30 days restores the workspace; otherwise it is permanently deleted after 30 days.",
      cancelBtnText: "Cancel",
      confirmBtnText: "Yes, archive",
      confirmActionFn: () => mutate({ id: tenant.id, archive: true }),
    });

  const requestRestore = (tenant: TenantArchiveTarget) =>
    showCustomAlertDialog({
      title: `Restore ${tenant.name}?`,
      description:
        "This clears the archived date, cancels scheduled deletion, restores access for the tenant's non-disabled users, and starts a fresh inactivity window for its current plan. Users disabled individually stay disabled.",
      cancelBtnText: "Cancel",
      confirmBtnText: "Yes, restore",
      confirmActionFn: () => mutate({ id: tenant.id, archive: false }),
    });

  return { requestArchive, requestRestore };
};
