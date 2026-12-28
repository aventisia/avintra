using System.Text.Json;
using AspNetToolkit.Enums;
using WorkspaceAPIs.Features.FlowVersion.Utils;

using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.VoiceAgent;

/// <summary>
/// Validates the VoiceAgent initial graph defaults.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class VoiceAgentInitialGraphHarness
{
    public static int Run()
    {
        var failures = 0;

        failures += RunCase("VoiceAgent initial graph starts without a selected language", () =>
        {
            using var flow = JsonDocument.Parse(
                InitialNodesAndEdgesUtil.GetInitialNodesAndEdges(FlowTypesEnum.VoiceAgent));
            var voiceNode = flow.RootElement.GetProperty("nodes").EnumerateArray()
                .First(node => node.GetProperty("type").GetString() == "aiNode");
            var voiceConfig = voiceNode.GetProperty("data").GetProperty("inputs").EnumerateArray()
                .First(input => input.GetProperty("key").GetString() == "__VoiceConfig__TextToSpeech")
                .GetProperty("value");

            AssertEqual(string.Empty, voiceConfig.GetProperty("language").GetString());
            AssertEqual(string.Empty, voiceConfig.GetProperty("voice").GetString());
        });

        Console.WriteLine($"\nVoiceAgent initial graph results: {(failures == 0 ? "ALL PASSED" : $"{failures} FAILED")}");
        return failures;
    }
}
