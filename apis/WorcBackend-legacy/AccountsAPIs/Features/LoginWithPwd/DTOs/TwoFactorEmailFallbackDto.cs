namespace AccountsAPIs.DTOs;

/// <summary>
/// Represents a request to send a fresh email code for an open two-factor challenge.
/// </summary>
public class TwoFactorEmailFallbackDto
{
    /// <summary>
    /// Gets or sets the challenge token of the attempt.
    /// </summary>
    [StringLength(128)]
    public required string ChallengeId { get; set; }
}
