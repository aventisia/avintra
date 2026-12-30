/** Represents a tenant's subscription details. */
export interface TenantSubscriptionDto {
  /** Unique identifier of the tenant subscription. */
  id: string;

  /** ID of the tenant using the subscription. */
  tenantId?: string;

  /** Subscription frequency (e.g., Monthly or Yearly). */
  frequency: "Monthly" | "Yearly";

  /** Status of the payment. */
  paymentStatus: "Pending" | "Successful" | "Failed" | "Refunded" | "Canceled";

  /** Whether the subscription is currently active. */
  isActive: boolean;

  /** Amount of credit available to the tenant subscription. */
  availableCredit: number;

  /** Display name of the subscription plan. */
  name?: string;

  /** Unique identifier of the linked subscription plan. */
  planId: string;

  /** Whether the subscription plan is disabled. */
  isDisabled?: boolean;

  /** Name of the user who created the subscription. */
  createdBy?: string;

  /** Timestamp of when the subscription was created. */
  createdOn?: string;

  /** Name of the user who last updated the subscription. */
  lastModifiedBy?: string;

  /** Timestamp of the most recent update to the subscription. */
  lastModifiedOn?: string;

  /** Razorpay payment URL for subscribing to this plan. */
  razorpayPaymentUrl?: string;

  /** Razorpay subscription ID associated with this tenant's subscription. */
  razorpaySubscriptionId?: string;

  /** Unique Razorpay Order ID associated with the subscription transaction. */
  razorpayOrderId?: string;
}
