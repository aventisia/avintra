// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { isSlideDeckHtml, parseSlideDeck } from "../slide-deck.util";

const DECK = `<!doctype html><html><head><title>Launch</title><style>.slide{width:1280px;height:720px}</style></head>
<body class="dark"><div class="deck">
<section class="slide"><h1>Goal</h1><p>Ship it</p></section>
<section class="slide cover"><svg><rect/></svg></section>
</div></body></html>`;

const sized = (body: string) => `<style>.slide{width:1280px;height:720px}</style>${body}`;

describe("isSlideDeckHtml", () => {
  it("recognises slide sections and leaves ordinary pages alone", () => {
    expect(isSlideDeckHtml(DECK)).toBe(true);
    expect(isSlideDeckHtml(sized("<section class='hero slide'>x</section>"))).toBe(true);
    expect(isSlideDeckHtml("<h1>Hello</h1>")).toBe(false);
  });

  it.each(["slides-list", "hero slide-in", "slide-container", "my-slide"])(
    "leaves a section with the class %s alone",
    (className) =>
      expect(isSlideDeckHtml(sized(`<section class="${className}">x</section>`))).toBe(false),
  );

  it("leaves a page with slides of another size alone", () => {
    expect(isSlideDeckHtml('<section class="slide">Testimonial</section>')).toBe(false);
  });
});

describe("parseSlideDeck", () => {
  it("counts the slides and labels them from their heading", () => {
    const deck = parseSlideDeck(DECK)!;
    expect(deck.count).toBe(2);
    expect(deck.labels).toEqual(["Goal", "Slide 2"]);
  });

  it("labels a slide with no heading from its words, and lists each slide's text by line", () => {
    const deck = parseSlideDeck(
      `<section class="slide"><style>p{}</style><p>Ship <b>it</b>!</p><div>Now<br>please</div></section>`,
    )!;
    expect(deck.labels).toEqual(["Ship it! Now please"]);
    expect(deck.texts).toEqual([["Ship it!", "Now", "please"]]);
  });

  it("builds a page with only one slide, keeping the styles and wrappers", () => {
    const deck = parseSlideDeck(DECK)!;
    const page = new DOMParser().parseFromString(deck.pageFor(1), "text/html");
    expect(page.querySelectorAll("section.slide")).toHaveLength(1);
    expect(page.querySelector("section.slide")?.classList.contains("cover")).toBe(true);
    expect(page.querySelector(".deck section")).not.toBeNull();
    expect(page.body.className).toBe("dark");
    expect(page.head.innerHTML).toContain(".slide{width:1280px;height:720px}");
    expect(page.head.innerHTML).toContain(
      "section.slide{position:fixed!important;inset:0!important",
    );
  });

  it("returns null when the page holds no slides", () => {
    expect(parseSlideDeck("<p>none</p>")).toBeNull();
  });

  it("never runs the page's scripts while splitting it", () => {
    const flag = globalThis as { __ran?: boolean };
    parseSlideDeck(`<script>globalThis.__ran = true</script><section class="slide">a</section>`);
    expect(flag.__ran).toBeUndefined();
  });
});
