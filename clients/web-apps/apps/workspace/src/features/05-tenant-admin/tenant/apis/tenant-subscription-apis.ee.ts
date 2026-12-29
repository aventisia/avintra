import { IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";

import { PaymentInfoDto } from "../dtos/payment-info-dto.ee";
import { PurchasePlanDto } from "../dtos/purchase-plan-dto.ee";
import { SubscriptionUpdateRequestDto } from "../dtos/subscription-update-request-dto.ee";
import { TenantSubscriptionDto } from "../dtos/tenant-subscription-dto.ee";

const baseAPIURL: string = `${import.meta.env.VITE_ACCOUNTS_API_PATH}/tenant-subscriptions`;

/** Upgrades the tenant's subscription plan based on the provided details. */
export const upgradePlan = (postObj: PurchasePlanDto) =>
  axiosInstance
    .put<IHttpResponse<PaymentInfoDto>>(`${baseAPIURL}/upgrade-plan`, postObj)
    .then((res) => res.data);

/** Schedules or replaces the billing frequency change for the tenant's active Pro subscription. */
export const updateSubscription = (subscriptionUpdateRequestDto: SubscriptionUpdateRequestDto) =>
  axiosInstance
    .put<IHttpResponse<TenantSubscriptionDto>>(
      `${baseAPIURL}/frequency`,
      subscriptionUpdateRequestDto,
    )
    .then((res) => res.data);

/** Cancels the scheduled billing frequency change for the tenant's active subscription. */
export const cancelFrequencyChange = (
  subscriptionUpdateRequestDto: Pick<SubscriptionUpdateRequestDto, "subscriptionId">,
) =>
  axiosInstance
    .put<IHttpResponse<TenantSubscriptionDto>>(
      `${baseAPIURL}/frequency/cancel`,
      subscriptionUpdateRequestDto,
    )
    .then((res) => res.data);
