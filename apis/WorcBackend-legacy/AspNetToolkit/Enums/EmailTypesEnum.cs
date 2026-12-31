namespace AspNetToolkit.Enums;

/// <summary>
/// Represents the types of emails that can be sent.
/// </summary>
public enum EmailTypesEnum
{
    /// <summary>
    /// Email type to send verification code to verify email address (Verify your email address).
    /// </summary>
    VerifyEmailAddress,

    /// <summary>
    /// Email type to send welcome email to user (Welcome to Aventisia!) on account creation.
    /// </summary>
    AccountCreated,

    /// <summary>
    /// Email Type to send verification code for 2FA.
    /// </summary>
    TwoFA,

    /// <summary>
    /// Email type to send verification code to reset password (Want to reset your password?).
    /// </summary>
    ResetPwd,

    /// <summary>
    /// Email type to send a password reset email (Your password has been reset).
    /// </summary>
    PwdReset,

    /// <summary>
    /// Email type to send email when password has ben updated successfully (Your password has been updated).
    /// </summary>
    PwdUpdated,

    /// <summary>
    /// Email type to send email when user submits a contact us form.
    /// </summary>
    ContactUsRequest,

    /// <summary>
    /// Request type to create verification code to verify new email address.
    /// </summary>
    UpdateEmail,

    /// <summary>
    /// Request type to create verification code to verify email address for account deactivation.
    /// </summary>
    AccountDeactivation,

    /// <summary>
    /// Email type to send notification when a subscription plan has been upgraded.
    /// </summary>
    SubscriptionPlanUpgrade,

    /// <summary>
    /// Email sent when a credit top-up payment is completed successfully.
    /// </summary>
    CreditTopUpPaymentSuccess,

    /// <summary>
    /// Email sent when a credit top-up payment fails.
    /// </summary>
    CreditTopUpPaymentFailed,

    /// <summary>
    /// Email sent when a subscription payment is completed successfully.
    /// </summary>
    SubscriptionPaymentSuccess,

    /// <summary>
    /// Email sent when a subscription payment fails.
    /// </summary>
    SubscriptionPaymentFailed,

    /// <summary>
    /// Email sent to remind the user that their subscription will expire soon.
    /// </summary>
    SubscriptionExpiryReminder,

    /// <summary>
    /// Email sent when a subscription plan has expired.
    /// </summary>
    SubscriptionExpired,

    /// <summary>
    /// Email type to send the one-time confirmation code that links a social provider account to an existing account.
    /// </summary>
    LinkSocialLogin,

    /// <summary>
    /// Email type to notify the account that a social provider sign-in was connected to it.
    /// </summary>
    SocialSignInConnected,

    /// <summary>
    /// Email sent to tenant admins when their tenant is archived and scheduled for permanent deletion.
    /// </summary>
    TenantArchiveDeletionNotice
}