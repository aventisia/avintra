import { describe, expect, it } from "vitest";

import { splitSkillMarkdownFrontMatter } from "../skill-markdown.util";

describe("splitSkillMarkdownFrontMatter", () => {
  it("splits leading YAML front matter from the Markdown body", () => {
    expect(
      splitSkillMarkdownFrontMatter(
        '---\nname: docx\ndescription: "Word docs"\n---\n# Heading\n\nBody',
      ),
    ).toEqual({
      frontMatter: 'name: docx\ndescription: "Word docs"',
      body: "# Heading\n\nBody",
    });
  });

  it("handles CRLF, leading blank lines and a BOM", () => {
    expect(splitSkillMarkdownFrontMatter("\uFEFF\r\n---\r\nname: demo\r\n---\r\nBody")).toEqual({
      frontMatter: "name: demo",
      body: "Body",
    });
  });

  it("returns the original content when there is no front matter", () => {
    expect(splitSkillMarkdownFrontMatter("# Heading\n\nBody")).toEqual({
      frontMatter: null,
      body: "# Heading\n\nBody",
    });
    expect(splitSkillMarkdownFrontMatter("---\nname: demo\n# Unclosed")).toEqual({
      frontMatter: null,
      body: "---\nname: demo\n# Unclosed",
    });
  });

  it("removes empty front matter but keeps the body", () => {
    expect(splitSkillMarkdownFrontMatter("---\n---\n# Heading")).toEqual({
      frontMatter: null,
      body: "# Heading",
    });
  });
});
