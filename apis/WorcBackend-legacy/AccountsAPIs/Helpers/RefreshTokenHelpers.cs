using System.Security.Cryptography;
using System.Text;

namespace AccountsAPIs.Helpers;

public static class RefreshTokenHelpers
{
    public static readonly TimeSpan ReplacedKeyGracePeriod = TimeSpan.FromSeconds(10);

    public static bool Matches(string expected, string? actual) =>
        actual != null && CryptographicOperations.FixedTimeEquals(Encoding.UTF8.GetBytes(expected), Encoding.UTF8.GetBytes(actual));

    public static bool IsAcceptedReplacedKey(ActiveSession session, string? actual) =>
        session.PreviousRefreshToken != null
        && Matches(session.PreviousRefreshToken, actual)
        && DateTimeOffset.UtcNow - session.LastRefreshOn <= ReplacedKeyGracePeriod;
}
