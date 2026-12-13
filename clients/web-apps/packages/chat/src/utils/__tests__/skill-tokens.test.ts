import {
  INLINE_SKILL_MAX_COUNT,
  extractInlineSkillNames,
  splitInlineSkillTokens,
} from "@avplatform/assistant-chat/skill-tokens";
import { describe, expect, it } from "vitest";

describe("skill tokens", () => {
  it("extracts inline skills and skips reserved commands", () => {
    expect(extractInlineSkillNames("/bullet-response tell me")).toEqual(["bullet-response"]);
    expect(extractInlineSkillNames("/new start")).toBeUndefined();
    expect(extractInlineSkillNames("/files start")).toBeUndefined();
    for (const command of ["table", "chart", "page", "diagram", "doc"]) {
      expect(extractInlineSkillNames(`/${command} start`)).toBeUndefined();
    }
    expect(extractInlineSkillNames("/a /b task")).toEqual(["a", "b"]);
  });

  it("returns undefined for empty text and non-tokens", () => {
    expect(extractInlineSkillNames("")).toBeUndefined();
    expect(extractInlineSkillNames("hello world")).toBeUndefined();
    expect(extractInlineSkillNames("a/b")).toBeUndefined();
  });

  it("splits pills from the remaining text", () => {
    expect(splitInlineSkillTokens("/bullet-response tell me")).toEqual({
      skills: ["bullet-response"],
      rest: "tell me",
    });
    expect(splitInlineSkillTokens("/bullet-response ")).toEqual({
      skills: ["bullet-response"],
      rest: "",
    });
    expect(splitInlineSkillTokens("hello /bullet-response world")).toEqual({
      skills: ["bullet-response"],
      rest: "hello world",
    });
  });

  it("keeps reserved commands in the remaining text", () => {
    expect(splitInlineSkillTokens("/new start")).toEqual({ skills: [], rest: "/new start" });
    expect(splitInlineSkillTokens("/bullet-response /new tell me")).toEqual({
      skills: ["bullet-response"],
      rest: "/new tell me",
    });
  });

  it("dedupes repeated skill tokens", () => {
    expect(extractInlineSkillNames("/alpha /alpha done")).toEqual(["alpha"]);
    expect(splitInlineSkillTokens("/alpha /alpha done")).toEqual({
      skills: ["alpha"],
      rest: "done",
    });
  });

  it("caps skills at the shared max in both helpers", () => {
    const tokens = Array.from({ length: INLINE_SKILL_MAX_COUNT + 5 }, (_, i) => `/skill${i}`).join(
      " ",
    );
    const names = extractInlineSkillNames(`${tokens} done`);
    expect(names).toHaveLength(INLINE_SKILL_MAX_COUNT);
    const split = splitInlineSkillTokens(`${tokens} done`);
    expect(split.skills).toHaveLength(INLINE_SKILL_MAX_COUNT);
    expect(split.skills).toEqual(names);
    expect(split.rest).toContain(`/skill${INLINE_SKILL_MAX_COUNT}`);
  });

  it("preserves newlines in the remaining text", () => {
    expect(splitInlineSkillTokens("/alpha hello\nworld")).toEqual({
      skills: ["alpha"],
      rest: "hello\nworld",
    });
    expect(splitInlineSkillTokens("hello\n/beta world")).toEqual({
      skills: ["beta"],
      rest: "hello\nworld",
    });
  });

  it("returns empty rest for empty text", () => {
    expect(splitInlineSkillTokens("")).toEqual({ skills: [], rest: "" });
  });
});
