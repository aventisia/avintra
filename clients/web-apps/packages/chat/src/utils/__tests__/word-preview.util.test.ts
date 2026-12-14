// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { stripActiveContent } from "../word-preview.util";

const strip = (html: string) => {
  const root = document.createElement("div");
  root.innerHTML = html;
  stripActiveContent(root);
  return root;
};

describe("stripActiveContent", () => {
  it("removes elements that can run code or load from outside", () => {
    const root = strip(
      `<p>kept</p><script>alert(1)</script><iframe src="https://x.test"></iframe><object data="x"></object><embed src="x"><link rel="stylesheet" href="https://x.test/a.css"><meta http-equiv="refresh" content="0;url=https://x.test"><base href="https://x.test/"><form action="https://x.test"><input></form><style>p{}</style>`,
    );
    expect(root.innerHTML).toBe("<p>kept</p>");
  });

  it("removes event handlers and links but keeps other attributes", () => {
    const root = strip(
      `<a href="https://x.test" onclick="alert(1)" class="c">link</a><svg><use xlink:href="https://x.test/s.svg#a"></use></svg><button formaction="https://x.test">go</button><div onmouseover="alert(1)" style="color:red">text</div>`,
    );
    expect(root.querySelector("a")!.hasAttribute("href")).toBe(false);
    expect(root.querySelector("a")!.hasAttribute("onclick")).toBe(false);
    expect(root.querySelector("a")!.className).toBe("c");
    expect(root.querySelector("use")!.attributes.length).toBe(0);
    expect(root.querySelector("button")!.hasAttribute("formaction")).toBe(false);
    expect(root.querySelector("div")!.hasAttribute("onmouseover")).toBe(false);
    expect(root.querySelector("div")!.getAttribute("style")).toBe("color:red");
  });

  it("keeps embedded images but drops images loaded from a URL", () => {
    const root = strip(
      `<img src="data:image/png;base64,AAAA"><img src="https://x.test/a.png"><img src="data:text/html;base64,AAAA"><img src="javascript:alert(1)">`,
    );
    const [inline, ...others] = [...root.querySelectorAll("img")];
    expect(inline!.getAttribute("src")).toBe("data:image/png;base64,AAAA");
    expect(others.every((image) => !image.hasAttribute("src"))).toBe(true);
  });
});
