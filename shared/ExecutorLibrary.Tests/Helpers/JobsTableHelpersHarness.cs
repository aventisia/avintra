using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.Helpers;

public static class JobsTableHelpersHarness
{
    public static int Run()
    {
        var failures = 0;
        failures += TestHarness.RunCase("ExecutionLocationBuildsVersionSuffix", BuildsVersionSuffix);
        failures += TestHarness.RunCase("ExecutionLocationBuildNormalizesVersionPrefix", NormalizesVersionPrefix);
        failures += TestHarness.RunCase("ExecutionLocationBuildSkipsMissingOrBlankVersion", SkipsMissingOrBlankVersion);
        failures += TestHarness.RunCase("ExecutionLocationParsesStoredVersionSuffix", ParsesStoredVersionSuffix);
        failures += TestHarness.RunCase("ExecutionLocationMatchRequiresExactVersionedRequest", MatchRequiresExactVersionedRequest);
        failures += TestHarness.RunCase("ExecutionLocationMatchAcceptsPlainMachineNameForVersionedJob", MatchAcceptsPlainMachineNameForVersionedJob);
        failures += TestHarness.RunCase("ExecutionLocationMatchDoesNotTreatVersionedRequestAsPlainName", MatchDoesNotTreatVersionedRequestAsPlainName);
        failures += TestHarness.RunCase("ExecutionLocationMatchKeepsExactAndLegacyLocations", MatchKeepsExactAndLegacyLocations);
        return failures;
    }

    private static void BuildsVersionSuffix()
    {
        AssertEqual(
            "machine_a (v1.3.8)",
            JobsTableHelpers.BuildMachineExecutionLocation("machine_a", "1.3.8"));
    }

    private static void NormalizesVersionPrefix()
    {
        AssertEqual(
            "machine_a (v1.3.8)",
            JobsTableHelpers.BuildMachineExecutionLocation("machine_a", "v1.3.8"));
        AssertEqual(
            "machine_a (v1.3.8)",
            JobsTableHelpers.BuildMachineExecutionLocation("machine_a", " V1.3.8 "));
    }

    private static void SkipsMissingOrBlankVersion()
    {
        AssertEqual(
            "machine_a",
            JobsTableHelpers.BuildMachineExecutionLocation("machine_a", null));
        AssertEqual(
            "machine_a",
            JobsTableHelpers.BuildMachineExecutionLocation("machine_a", "   "));
        AssertEqual(
            "machine_a",
            JobsTableHelpers.BuildMachineExecutionLocation("machine_a", "v"));
    }

    private static void ParsesStoredVersionSuffix()
    {
        AssertEqual("machine_a", JobsTableHelpers.GetMachineNameFromExecutionLocation("machine_a (v1.3.8)"));
        AssertEqual("machine_a", JobsTableHelpers.GetMachineNameFromExecutionLocation("  machine_a (v1.3.8)  "));
        AssertEqual("machine_a", JobsTableHelpers.GetMachineNameFromExecutionLocation("machine_a"));
        AssertTrue(JobsTableHelpers.HasMachineExecutionLocationVersion("machine_a (v1.3.8)"));
        AssertTrue(!JobsTableHelpers.HasMachineExecutionLocationVersion("machine_a"));
        AssertTrue(!JobsTableHelpers.HasMachineExecutionLocationVersion("machine_a (v1.3.8"));
    }

    private static void MatchRequiresExactVersionedRequest()
    {
        AssertTrue(JobsTableHelpers.MatchesExecutionLocation("machine_a (v1.3.8)", "machine_a (v1.3.8)"));
        AssertTrue(JobsTableHelpers.MatchesExecutionLocation("MACHINE_A (v1.3.8)", "machine_a (v1.3.8)"));
        AssertTrue(!JobsTableHelpers.MatchesExecutionLocation("machine_a (v1.3.8)", "machine_a (v1.3.7)"));
    }

    private static void MatchAcceptsPlainMachineNameForVersionedJob()
    {
        AssertTrue(JobsTableHelpers.MatchesExecutionLocation("machine_a (v1.3.8)", "machine_a"));
        AssertTrue(JobsTableHelpers.MatchesExecutionLocation("machine_a (v1.3.8)", " MACHINE_A "));
        AssertTrue(JobsTableHelpers.MatchesExecutionLocation("machine_a", "machine_a"));
    }

    private static void MatchDoesNotTreatVersionedRequestAsPlainName()
    {
        AssertTrue(!JobsTableHelpers.MatchesExecutionLocation("machine_a", "machine_a (v1.3.8)"));
        AssertTrue(!JobsTableHelpers.MatchesExecutionLocation("machine_a (v1.3.8)", "machine_a (v1.3.8) extra"));
    }

    private static void MatchKeepsExactAndLegacyLocations()
    {
        AssertTrue(JobsTableHelpers.MatchesExecutionLocation("Cloud", "cloud"));
        AssertTrue(JobsTableHelpers.MatchesExecutionLocation("Web Server", " web server "));
        AssertTrue(!JobsTableHelpers.MatchesExecutionLocation("Cloud", "Web Server"));
        AssertTrue(!JobsTableHelpers.MatchesExecutionLocation(null, "Cloud"));
        AssertTrue(!JobsTableHelpers.MatchesExecutionLocation("machine_a", "machine_b"));
    }
}
