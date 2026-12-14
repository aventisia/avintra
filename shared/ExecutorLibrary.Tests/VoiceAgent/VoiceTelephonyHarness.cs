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

        Console.WriteLine($"\nResults: {(failures == 0 ? "ALL PASSED" : $"{failures} FAILED")}");
        return failures;
    }
}
