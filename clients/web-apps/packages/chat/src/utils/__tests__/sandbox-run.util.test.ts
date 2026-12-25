import { describe, expect, it } from "vitest";

import {
  describeAutomationSources,
  isSandboxToolName,
  readSandboxFileNames,
  readSandboxRun,
  readSkillScriptRun,
} from "../sandbox-run.util";

describe("readSandboxRun", () => {
  it("shows the program as written, not as JSON", () => {
    expect(readSandboxRun({ code: "print(1)\nprint(2)" }, undefined)).toEqual({
      code: "print(1)\nprint(2)",
      output: null,
    });
  });

  it("shows what the program printed with its files", () => {
    const result = JSON.stringify({
      exit_code: 0,
      stdout: "42\n",
      stderr: "",
      files_saved_to_chat: ["chart.png"],
    });
    expect(readSandboxRun({ code: "x" }, result).output).toBe("42\nFiles: chart.png");
  });

  it("shows errors, limits and dropped files", () => {
    const result = JSON.stringify({
      exit_code: 1,
      stdout: "",
      stderr: "Traceback\n",
      notes: ["The run hit its time limit and was stopped."],
      files_not_saved: [{ name: "big.csv", reason: "the file is larger than 10 MB" }],
    });
    expect(readSandboxRun({ code: "x" }, result).output).toBe(
      "stderr:\nTraceback\nThe run hit its time limit and was stopped.\nNot saved: big.csv (the file is larger than 10 MB)\nExit code 1",
    );
  });

  it("passes a plain message through, such as the sandbox being busy", () => {
    expect(readSandboxRun({ code: "x" }, "The code sandbox is busy.").output).toBe(
      "The code sandbox is busy.",
    );
  });

  it("marks a run that printed nothing", () => {
    expect(readSandboxRun({}, JSON.stringify({ exit_code: 0, stdout: "" }))).toEqual({
      code: null,
      output: "(no output)",
    });
  });
});

describe("readSandboxFileNames", () => {
  it("lists the files the run saved to the chat", () => {
    expect(
      readSandboxFileNames(JSON.stringify({ files_saved_to_chat: ["a.png", "b.csv"] })),
    ).toEqual(["a.png", "b.csv"]);
  });

  it("is empty while the run has no result or a plain-text one", () => {
    expect(readSandboxFileNames(undefined)).toEqual([]);
    expect(readSandboxFileNames("The code sandbox is busy")).toEqual([]);
  });
});

describe("readSkillScriptRun", () => {
  it("names the skill, the script and its inputs", () => {
    expect(
      readSkillScriptRun({
        skill_name: "report-builder",
        file_name: "report.py",
        inputs: { month: "May" },
      }),
    ).toBe('Skill: report-builder\nScript: report.py\nInputs: {"month":"May"}');
  });

  it("lists the command-line arguments", () => {
    expect(
      readSkillScriptRun({
        skill_name: "pptx",
        file_name: "scripts/thumbnail.py",
        arguments: ["deck.pptx", "--cols", 3],
      }),
    ).toBe("Skill: pptx\nScript: scripts/thumbnail.py\nArguments: deck.pptx --cols 3");
  });

  it("names a call without inputs", () => {
    expect(readSkillScriptRun({ skill_name: "report-builder", file_name: "report.py" })).toBe(
      "Skill: report-builder\nScript: report.py",
    );
  });

  it("is empty when the call names no script", () => {
    expect(readSkillScriptRun({})).toBeNull();
    expect(readSkillScriptRun({ skill_name: "report-builder" })).toBeNull();
  });
});

describe("isSandboxToolName", () => {
  it("accepts both tools that run code and their files", () => {
    expect(isSandboxToolName("run_python")).toBe(true);
    expect(isSandboxToolName("run_skill_script")).toBe(true);
    expect(isSandboxToolName("web_search")).toBe(false);
  });
});

describe("save_automation step", () => {
  it("shows the saved script and the files it saved", () => {
    expect(isSandboxToolName("save_automation")).toBe(true);
    const view = readSandboxRun({ script: "print(1)" }, '{"files_saved_to_chat":["a.html"]}');
    expect(view).toEqual({ code: "print(1)", output: "Files: a.html" });
  });
});

describe("describeAutomationSources", () => {
  it("names every read, the follow-up one included", () => {
    const text = describeAutomationSources([
      { label: "Mail", tool: "list", arguments: { q: "x" }, for_each: { tool: "get" } },
    ]);
    expect(text).toBe('Mail: list {"q":"x"}\n  then for each: get {}');
    expect(describeAutomationSources(undefined)).toBe("None");
  });
});
