using WorkspaceAPIs.Features.VoiceTelephony;
using WorkspaceAPIs.Features.VoiceTelephony.DTOs;
using WorkspaceAPIs.Features.VoiceTelephony.Service;
using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.VoiceAgent;

/// <summary>
/// Validates the phone-channel caller identity matches the worker's RoomIO user identity.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class VoiceTelephonyHarness
{
    public static int Run()
    {
        var failures = 0;

        failures += RunCase("T1 phone caller identity matches the worker's user identity", () =>
        {
            var ownerUserId = Guid.Parse("22222222-2222-2222-2222-222222222222");

            AssertEqual(
                "user-22222222-2222-2222-2222-222222222222",
                VoiceTelephonyService.BuildChannelCallerIdentity(ownerUserId));
        });

        failures += RunCase("T2 empty owner falls back to the bare user identity", () =>
            AssertEqual("user", VoiceTelephonyService.BuildChannelCallerIdentity(Guid.Empty)));

        failures += RunCase("T3 blank welcome message falls back to Welcome.", () =>
        {
            foreach (var blank in new string?[] { null, "", "   ", "\t\n" })
                AssertContains(
                    """<Say voice="alice">Welcome. Press 1 for Support.</Say>""",
                    MenuTwiML(blank));
        });

        failures += RunCase("T4 welcome message collapses whitespace", () =>
        {
            AssertContains(
                """<Say voice="alice">Hello there, friend. Press 1 for Support.</Say>""",
                MenuTwiML("  Hello\t\nthere,   friend.  "));
        });

        failures += RunCase("T5 long welcome message is truncated and trimmed", () =>
        {
            var truncated = new string('a', 499);
            var twiml = MenuTwiML($"{truncated} b");
            AssertContains($"""<Say voice="alice">{truncated} Press 1 for Support.</Say>""", twiml);
            AssertTrue(!twiml.Contains(" b", StringComparison.Ordinal), "The overflow should be cut off.");
        });

        failures += RunCase("T6 welcome message is XML-escaped", () =>
        {
            AssertContains(
                """<Say voice="alice">Hi &lt;team&gt; &amp; friends Press 1 for Support.</Say>""",
                MenuTwiML("Hi <team> & friends"));
        });

        failures += RunCase("T7 retry prompt ignores the custom welcome message", () =>
        {
            var twiml = MenuTwiML("Custom greeting.", isRetry: true);
            AssertTrue(
                !twiml.Contains("Custom greeting.", StringComparison.Ordinal),
                "Retry should not speak the welcome message.");
            AssertContains(
                """<Say voice="alice">Sorry, that option is not available. Press 1 for Support.</Say>""",
                twiml);
        });

        Console.WriteLine($"\nResults: {(failures == 0 ? "ALL PASSED" : $"{failures} FAILED")}");
        return failures;
    }

    private static string MenuTwiML(string? welcomeMessage, bool isRetry = false) =>
        VoiceTelephonyUrls.BuildMenuTwiML(
            new InboundMenuOptionDto[]
            {
                new()
                {
                    Digits = "1",
                    FlowId = Guid.Parse("33333333-3333-3333-3333-333333333333"),
                    FlowName = "Support",
                },
            },
            "https://example.test/assist/voice/telephony/inbound/menu?attempt=1",
            isRetry,
            welcomeMessage);

    private static void AssertContains(string expected, string actual)
    {
        if (!actual.Contains(expected, StringComparison.Ordinal))
            throw new InvalidOperationException($"Expected a value containing '{expected}', got '{actual}'.");
    }
}
