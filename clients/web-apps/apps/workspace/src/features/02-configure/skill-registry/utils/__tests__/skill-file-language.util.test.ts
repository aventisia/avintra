import { describe, expect, it } from "vitest";

import { getSkillFileLanguage, isMarkdownSkillFile } from "../skill-file-language.util";

describe("getSkillFileLanguage", () => {
  it("maps supported skill file extensions to editor languages", () => {
    expect(getSkillFileLanguage("SKILL.md")).toBe("markdown");
    expect(getSkillFileLanguage("references/guide.markdown")).toBe("markdown");
    expect(getSkillFileLanguage("scripts/run.py")).toBe("python");
    expect(getSkillFileLanguage("scripts/run.js")).toBe("javascript");
    expect(getSkillFileLanguage("src/helper.ts")).toBe("typescript");
    expect(getSkillFileLanguage("data/config.json")).toBe("json");
    expect(getSkillFileLanguage("config/settings.yaml")).toBe("yaml");
    expect(getSkillFileLanguage("config/settings.yml")).toBe("yaml");
    expect(getSkillFileLanguage("scripts/run.sh")).toBe("shell");
    expect(getSkillFileLanguage("scripts/run.ps1")).toBe("powershell");
  });

  it("falls back to plain text for CSV, text and unknown paths", () => {
    expect(getSkillFileLanguage("data/rows.csv")).toBe("text");
    expect(getSkillFileLanguage("notes.txt")).toBe("text");
    expect(getSkillFileLanguage("references/README.md")).toBe("markdown");
    expect(getSkillFileLanguage("assets/unknown.bin")).toBe("text");
  });

  it("detects markdown files ignoring case in nested folders", () => {
    expect(isMarkdownSkillFile("SKILL.MD")).toBe(true);
    expect(isMarkdownSkillFile("references/guide.markdown")).toBe(true);
    expect(isMarkdownSkillFile("scripts/run.py")).toBe(false);
    expect(isMarkdownSkillFile("notes.md.txt")).toBe(false);
  });
});
