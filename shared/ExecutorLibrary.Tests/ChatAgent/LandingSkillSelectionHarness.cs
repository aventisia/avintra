using WorkspaceAPIs.Features.Chats.StreamingChat.Service;

using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.ChatAgent;

/// <summary>
/// Validates the landing skill catalog split between explicit old-client picks and
/// the auto-use catalog Home `/` can offer.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class LandingSkillSelectionHarness
{
    /// <summary>Runs the landing skill selection cases and returns the failure count.</summary>
    public static int Run()
    {
        var failures = 0;

        failures += RunCase("LandingSkillCatalogHidesReservedCommandsFromAutoUse", () =>
        {
            var (skillNames, availableSkillNames) = StreamingChatService.SelectLandingSkills(
                new[] { "summarizer", "new", "files", "table", "chart", "page", "diagram", "doc", "sql-generator" },
                null);

            AssertEqual("<null>", Names(skillNames));
            AssertEqual("summarizer,sql-generator", Names(availableSkillNames));
        });

        failures += RunCase("LandingOldClientPicksAreValidatedAgainstTheVisibleCatalog", () =>
        {
            var (skillNames, availableSkillNames) = StreamingChatService.SelectLandingSkills(
                new[] { "email-writer", "summarizer" },
                new List<string> { "Email-Writer", "inactive-skill", "unshared-skill" });

            AssertEqual("email-writer", Names(skillNames));
            AssertEqual("email-writer,summarizer", Names(availableSkillNames));
        });

        failures += RunCase("LandingHiddenPicksAreRejectedNullWhenNoneRemain", () =>
        {
            var (skillNames, availableSkillNames) = StreamingChatService.SelectLandingSkills(
                new[] { "email-writer" },
                new List<string> { "disabled-skill", "tenant-disabled-skill", "unshared-skill" });

            AssertEqual("<null>", Names(skillNames));
            AssertEqual("email-writer", Names(availableSkillNames));
        });

        failures += RunCase("LandingReservedOnlyCatalogYieldsNoAutoCatalog", () =>
        {
            var (skillNames, availableSkillNames) = StreamingChatService.SelectLandingSkills(
                new[] { "doc", "table" },
                null);

            AssertEqual("<null>", Names(skillNames));
            AssertEqual("<null>", Names(availableSkillNames));
        });

        return failures;
    }

    private static string Names(List<string>? names) =>
        names is null ? "<null>" : string.Join(",", names);
}
