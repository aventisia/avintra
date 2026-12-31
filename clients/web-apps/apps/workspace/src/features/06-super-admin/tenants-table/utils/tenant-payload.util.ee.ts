import { type CrudActionType } from "@avplatform/ui/types";
import { z } from "zod";

import { tenantZodSchema } from "../constants/tenant-zod-schema.constant.ee";
import { TenantProvisioningUserDto } from "../dtos/tenant-provisioning-user.dto.ee";

type TenantFormData = z.infer<typeof tenantZodSchema>;

type TenantRequestPayload = Omit<
  TenantFormData,
  "supportUser" | "clientFirstUser" | "lastModifiedBy" | "lastModifiedOn"
> & {
  supportUser?: TenantProvisioningUserDto;
  clientFirstUser?: TenantProvisioningUserDto;
  lastModifiedBy: string;
  lastModifiedOn: string;
};

const emptyProvisioningUser = (): TenantProvisioningUserDto => ({
  firstName: "",
  lastName: "",
  email: "",
});

const isProvisioningUserEmpty = (user: TenantProvisioningUserDto) =>
  user.firstName.trim() === "" && user.lastName.trim() === "" && user.email.trim() === "";

const buildTenantRequestPayload = (
  formData: TenantFormData,
  crudAction: CrudActionType,
  lastModifiedBy: string,
): TenantRequestPayload => {
  const { supportUser, clientFirstUser, ...tenantFormData } = formData;
  return {
    ...tenantFormData,
    ...(crudAction === "create"
      ? {
          ...(isProvisioningUserEmpty(supportUser) ? {} : { supportUser }),
          ...(isProvisioningUserEmpty(clientFirstUser) ? {} : { clientFirstUser }),
        }
      : {}),
    lastModifiedBy,
    lastModifiedOn: new Date().toISOString(),
  };
};

export { buildTenantRequestPayload, emptyProvisioningUser };
