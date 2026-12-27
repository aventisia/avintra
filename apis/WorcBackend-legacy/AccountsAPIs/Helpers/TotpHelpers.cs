using System.Buffers.Binary;
using System.Globalization;

namespace AccountsAPIs.Helpers;

/// <summary>
/// Generates and verifies RFC 6238 SHA-1 six-digit authenticator codes and builds the setup key and URI.
/// </summary>
public static class TotpHelpers
{
    private const string Base32Alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    private const int KeyLengthInBytes = 20;
    private const int Digits = 6;
    private const int PeriodSeconds = 30;
    private const int AllowedStepDrift = 1;

    public static string GenerateKey()
    {
        var keyBytes = RandomNumberGenerator.GetBytes(KeyLengthInBytes);
        return EncodeBase32(keyBytes);
    }

    public static string BuildOtpauthUri(string issuer, string accountLabel, string secretKey) =>
        $"otpauth://totp/{Uri.EscapeDataString(issuer)}:{Uri.EscapeDataString(accountLabel)}" +
        $"?secret={secretKey}&issuer={Uri.EscapeDataString(issuer)}&algorithm=SHA1&digits={Digits}&period={PeriodSeconds}";

    public static bool VerifyCode(string secretKey, string? code, DateTimeOffset now) =>
        VerifyCodeAndGetStep(secretKey, code, now).HasValue;

    public static long? VerifyCodeAndGetStep(string secretKey, string? code, DateTimeOffset now)
    {
        var trimmedCode = code?.Trim();
        if (string.IsNullOrEmpty(trimmedCode) || trimmedCode.Length != Digits || !trimmedCode.All(char.IsAsciiDigit))
            return null;

        var keyBytes = DecodeBase32(secretKey);
        if (keyBytes == null || keyBytes.Length == 0)
            return null;

        var currentStep = now.ToUnixTimeSeconds() / PeriodSeconds;
        for (var offset = -AllowedStepDrift; offset <= AllowedStepDrift; offset++)
        {
            var step = currentStep + offset;
            var expectedCode = ComputeCode(keyBytes, step);
            if (CryptographicOperations.FixedTimeEquals(
                    Encoding.ASCII.GetBytes(expectedCode),
                    Encoding.ASCII.GetBytes(trimmedCode)))
                return step;
        }

        return null;
    }

    private static string ComputeCode(byte[] keyBytes, long counter)
    {
        Span<byte> counterBytes = stackalloc byte[8];
        BinaryPrimitives.WriteInt64BigEndian(counterBytes, counter);

        using var hmac = new HMACSHA1(keyBytes);
        var hash = hmac.ComputeHash(counterBytes.ToArray());
        var offset = hash[^1] & 0x0F;
        var binaryCode =
            ((hash[offset] & 0x7F) << 24) |
            ((hash[offset + 1] & 0xFF) << 16) |
            ((hash[offset + 2] & 0xFF) << 8) |
            (hash[offset + 3] & 0xFF);

        return (binaryCode % 1_000_000).ToString("D6", CultureInfo.InvariantCulture);
    }

    private static string EncodeBase32(byte[] data)
    {
        var result = new StringBuilder((data.Length * 8 + 4) / 5);
        var buffer = 0;
        var bitsLeft = 0;

        foreach (var value in data)
        {
            buffer = (buffer << 8) | value;
            bitsLeft += 8;
            while (bitsLeft >= 5)
            {
                bitsLeft -= 5;
                result.Append(Base32Alphabet[(buffer >> bitsLeft) & 0x1F]);
            }
        }

        if (bitsLeft > 0)
            result.Append(Base32Alphabet[(buffer << (5 - bitsLeft)) & 0x1F]);

        return result.ToString();
    }

    private static byte[]? DecodeBase32(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
            return null;

        var normalized = value.Trim().TrimEnd('=').Replace(" ", string.Empty).ToUpperInvariant();
        var result = new List<byte>(normalized.Length * 5 / 8);
        var buffer = 0;
        var bitsLeft = 0;

        foreach (var character in normalized)
        {
            var index = Base32Alphabet.IndexOf(character);
            if (index < 0)
                return null;

            buffer = (buffer << 5) | index;
            bitsLeft += 5;
            if (bitsLeft < 8)
                continue;

            bitsLeft -= 8;
            result.Add((byte)((buffer >> bitsLeft) & 0xFF));
        }

        return result.ToArray();
    }
}
