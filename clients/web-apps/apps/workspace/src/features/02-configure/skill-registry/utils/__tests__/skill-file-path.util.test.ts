import { describe, expect, it } from "vitest";

import {
  buildRenamedSkillFilePath,
  getSkillFileExtension,
  isRootSkillMarkdown,
  isSkillFileInFolder,
  isSupportedSkillFile,
  validateSkillFileContent,
  validateSkillFilePath,
  validateSkillFolderPath,
} from "../skill-file-path.util";

describe("skill file path validation", () => {
  it("accepts supported nested relative paths", () => {
    expect(validateSkillFilePath("SKILL.md")).toBeNull();
    expect(validateSkillFilePath("references/guide.md")).toBeNull();
    expect(validateSkillFilePath("scripts/lib/run.PY")).toBeNull();
    expect(validateSkillFilePath("data/settings.JSON", ["README.md"])).toBeNull();
  });

  it("rejects unsafe and unsupported paths", () => {
    expect(validateSkillFilePath("")).toContain("required");
    expect(validateSkillFilePath("../escape.md")).toContain("'.' or '..'");
    expect(validateSkillFilePath("references/./guide.md")).toContain("'.' or '..'");
    expect(validateSkillFilePath("references\\guide.md")).toContain("forward slashes");
    expect(validateSkillFilePath("/references/guide.md")).toContain("leading or trailing");
    expect(validateSkillFilePath("references//guide.md")).toContain("'.' or '..'");
    expect(validateSkillFilePath("references/guide.md/")).toContain("leading or trailing");
    expect(validateSkillFilePath("references/CON.md")).toContain("reserved Windows names");
    expect(validateSkillFilePath("scripts/com1.txt")).toContain("reserved Windows names");
    expect(validateSkillFilePath("scripts/notes.md.")).toContain("end with a dot or space");
    expect(validateSkillFilePath("scripts /notes.md")).toContain("end with a dot or space");
    expect(validateSkillFilePath("scripts/note:1.md")).toContain(
      "characters Windows does not allow",
    );
    expect(validateSkillFilePath("scripts/bad\u0000name.md")).toContain("control characters");
    expect(validateSkillFilePath(`${"a".repeat(256)}.md`)).toContain("255 characters");
    expect(validateSkillFilePath("assets/image.png")).toContain("Unsupported file type");
  });

  it("rejects duplicates ignoring case and surrounding whitespace", () => {
    expect(validateSkillFilePath("references/Guide.md", ["references/guide.md"])).toContain(
      "already exists",
    );
    expect(validateSkillFilePath("scripts/run.py", [" scripts/RUN.py "])).toContain(
      "already exists",
    );
  });

  it("enforces the 1 MB content limit by UTF-8 bytes", () => {
    expect(validateSkillFileContent("a".repeat(1024 * 1024))).toBeNull();
    expect(validateSkillFileContent("a".repeat(1024 * 1024 + 1))).toContain("1 MB");
    expect(validateSkillFileContent("é".repeat(512 * 1024 + 1))).toContain("1 MB");
  });

  it("maps files under a renamed folder path ignoring case", () => {
    expect(isSkillFileInFolder("Scripts/lib/run.py", "scripts")).toBe(true);
    expect(isSkillFileInFolder("scripts2/run.py", "scripts")).toBe(false);
    expect(isSkillFileInFolder("scripts", "scripts")).toBe(false);
    expect(buildRenamedSkillFilePath("scripts/lib/run.py", "scripts", "tools")).toBe(
      "tools/lib/run.py",
    );
    expect(buildRenamedSkillFilePath("Scripts/run.py", "scripts", "tools/lib")).toBe(
      "tools/lib/run.py",
    );
    expect(buildRenamedSkillFilePath("references/guide.md", "scripts", "tools")).toBe(
      "references/guide.md",
    );
  });

  it("validates folder rename paths, collisions and moved path lengths", () => {
    const files = ["SKILL.md", "scripts/run.py", "scripts/lib/util.py", "references/guide.md"];
    expect(validateSkillFolderPath("tools", files, "scripts")).toBeNull();
    expect(validateSkillFolderPath("Tools", files, "scripts")).toBeNull();
    expect(validateSkillFolderPath("Scripts", files, "scripts")).toBeNull();
    expect(validateSkillFolderPath("", files, "scripts")).toContain("required");
    expect(validateSkillFolderPath("../escape", files, "scripts")).toContain("'.' or '..'");
    expect(validateSkillFolderPath("tool\\s", files, "scripts")).toContain(
      "forward slashes in the folder path",
    );
    expect(validateSkillFolderPath("scripts/inner", files, "scripts")).toContain("inside itself");
    expect(validateSkillFolderPath("references", files, "scripts")).toContain("already exists");
    expect(validateSkillFolderPath("references/guide.md", files, "scripts")).toContain(
      "already exists",
    );
    expect(validateSkillFolderPath("a".repeat(256), files, "scripts")).toContain("255 characters");
    expect(validateSkillFolderPath("a".repeat(250), ["scripts/run.py"], "scripts")).toContain(
      "longer than 255 characters",
    );
  });

  it("detects extensions and root SKILL.md ignoring case", () => {
    expect(getSkillFileExtension("references/guide.MD")).toBe(".md");
    expect(getSkillFileExtension("scripts/run.py")).toBe(".py");
    expect(getSkillFileExtension("scripts/README")).toBe("");
    expect(isSupportedSkillFile("notes.yaml")).toBe(true);
    expect(isSupportedSkillFile("notes.ps1")).toBe(true);
    expect(isSupportedSkillFile("assets/logo.svg")).toBe(false);
    expect(isRootSkillMarkdown("SKILL.md")).toBe(true);
    expect(isRootSkillMarkdown("skill.MD")).toBe(true);
    expect(isRootSkillMarkdown("references/SKILL.md")).toBe(false);
  });
});
