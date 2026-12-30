/** Request DTO for scheduling or cancelling a tenant's billing frequency change. */
export interface SubscriptionUpdateRequestDto {
  /** Subscription ID to identify the subscription to update. */
  subscriptionId: string;

  /** Unique identifier for the subscription plan. */
  planId: string;

  /** Frequency of the subscription plan. */
  frequency: "Monthly" | "Yearly";
}
