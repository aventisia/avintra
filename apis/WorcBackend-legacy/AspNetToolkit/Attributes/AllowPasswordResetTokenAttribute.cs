namespace AspNetToolkit.Attributes;

/// <summary>
/// Accepts the password-reset token on an endpoint; every other endpoint refuses it as a sign-in.
/// </summary>
[AttributeUsage(AttributeTargets.Method)]
public class AllowPasswordResetTokenAttribute : Attribute
{
    /// <summary>The claim that names what a single-purpose token is for.</summary>
    public const string PurposeClaimType = "purpose";

    /// <summary>The purpose of the token issued after a password-reset code is verified.</summary>
    public const string Purpose = "pwd-reset";
}
