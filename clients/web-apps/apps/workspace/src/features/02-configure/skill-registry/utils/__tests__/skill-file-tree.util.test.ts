import { describe, expect, it } from "vitest";

import {
  buildSkillFileTree,
  getDefaultSkillFilePath,
  getFileNodeId,
  getFolderNodeId,
  getNeighborSkillFilePath,
  getOrderedSkillFilePaths,
} from "../skill-file-tree.util";

const files = [
  { fileName: "references/nested/notes.txt" },
  { fileName: "scripts/run.py" },
  { fileName: "references/guide.md" },
  { fileName: "SKILL.md" },
  { fileName: "scripts/lib/util.py" },
];

describe("buildSkillFileTree", () => {
  it("derives nested folders with descendant file counts", () => {
    const tree = buildSkillFileTree(files);

    expect(tree.rootChildren[0]).toBe(getFileNodeId("SKILL.md"));
    expect(tree.rootChildren).toEqual([
      getFileNodeId("SKILL.md"),
      getFolderNodeId("references"),
      getFolderNodeId("scripts"),
    ]);

    const references = tree.nodes[getFolderNodeId("references")];
    const nested = tree.nodes[getFolderNodeId("references/nested")];
    const scripts = tree.nodes[getFolderNodeId("scripts")];
    const lib = tree.nodes[getFolderNodeId("scripts/lib")];

    expect(references).toMatchObject({ kind: "folder", name: "references", fileCount: 2 });
    expect(nested).toMatchObject({ kind: "folder", name: "nested", fileCount: 1 });
    expect(scripts).toMatchObject({ kind: "folder", name: "scripts", fileCount: 2 });
    expect(lib).toMatchObject({ kind: "folder", name: "lib", fileCount: 1 });

    expect(tree.childrenByParent[getFolderNodeId("references")]).toEqual([
      getFolderNodeId("references/nested"),
      getFileNodeId("references/guide.md"),
    ]);
    expect(tree.childrenByParent[getFolderNodeId("scripts")]).toEqual([
      getFolderNodeId("scripts/lib"),
      getFileNodeId("scripts/run.py"),
    ]);
  });

  it("pins root SKILL.md first regardless of case", () => {
    const tree = buildSkillFileTree([
      { fileName: "scripts/run.py" },
      { fileName: "skill.md" },
      { fileName: "README.md" },
    ]);

    expect(tree.rootChildren.slice(0, 3)).toEqual([
      getFileNodeId("skill.md"),
      getFolderNodeId("scripts"),
      getFileNodeId("README.md"),
    ]);
  });

  it("only creates folders for paths that currently hold files", () => {
    const withFolder = buildSkillFileTree([{ fileName: "references/guide.md" }]);
    const withoutFolder = buildSkillFileTree([{ fileName: "SKILL.md" }]);

    expect(withFolder.nodes[getFolderNodeId("references")]).toBeDefined();
    expect(withoutFolder.nodes[getFolderNodeId("references")]).toBeUndefined();
    expect(Object.keys(withoutFolder.nodes)).toEqual([getFileNodeId("SKILL.md")]);
  });

  it("expands every folder and lists files in depth-first order", () => {
    const tree = buildSkillFileTree(files);

    expect(tree.expandedFolderIds).toEqual([
      getFolderNodeId("references"),
      getFolderNodeId("references/nested"),
      getFolderNodeId("scripts"),
      getFolderNodeId("scripts/lib"),
    ]);
    expect(getOrderedSkillFilePaths(files)).toEqual([
      "SKILL.md",
      "references/nested/notes.txt",
      "references/guide.md",
      "scripts/lib/util.py",
      "scripts/run.py",
    ]);
  });

  it("uses case-insensitive node ids so selection matches file casing", () => {
    expect(getFileNodeId("References/Guide.md")).toBe(getFileNodeId("references/guide.md"));
    expect(getFolderNodeId("Scripts")).toBe(getFolderNodeId("scripts"));
  });
});

describe("skill file selection", () => {
  it("defaults to root SKILL.md, otherwise the first file in tree order", () => {
    expect(getDefaultSkillFilePath(files)).toBe("SKILL.md");
    expect(getDefaultSkillFilePath([{ fileName: "scripts/run.py" }])).toBe("scripts/run.py");
    expect(getDefaultSkillFilePath([])).toBeNull();
  });

  it("selects the next neighboring file, falling back to the previous one", () => {
    const ordered = [{ fileName: "a.md" }, { fileName: "b.md" }, { fileName: "c.md" }];

    expect(getNeighborSkillFilePath(ordered, "a.md")).toBe("b.md");
    expect(getNeighborSkillFilePath(ordered, "b.md")).toBe("c.md");
    expect(getNeighborSkillFilePath(ordered, "c.md")).toBe("b.md");
    expect(getNeighborSkillFilePath([{ fileName: "a.md" }], "a.md")).toBeNull();
    expect(getNeighborSkillFilePath([...ordered, { fileName: "SKILL.md" }], "b.md")).toBe("c.md");
  });
});
