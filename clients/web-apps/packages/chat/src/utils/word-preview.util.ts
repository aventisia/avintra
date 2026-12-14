// IMPORTANT NOTE: the file is untrusted. This policy rides inside the page, on top of the preview host's own, so no script runs and nothing loads but inline styles and data: images.
const WORD_PAGE_POLICY =
  "default-src 'none'; img-src data:; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'";

const DROPPED_ELEMENTS = "script,iframe,frame,object,embed,link,meta,base,form,style";

/** Removes everything in rendered Word markup that could run, navigate or load from outside. */
export const stripActiveContent = (root: Element) => {
  root.querySelectorAll(DROPPED_ELEMENTS).forEach((element) => element.remove());
  root.querySelectorAll("*").forEach((element) => {
    for (const { name, value } of [...element.attributes]) {
      const attribute = name.toLowerCase();
      const isExternal =
        attribute === "href" ||
        attribute === "xlink:href" ||
        attribute === "formaction" ||
        attribute === "srcdoc" ||
        (attribute === "src" && !/^data:image\//iu.test(value));
      if (attribute.startsWith("on") || isExternal) element.removeAttribute(name);
    }
  });
};

/** A full page showing the Word document, ready for the isolated preview frame. */
export const buildWordPage = async (bytes: Uint8Array): Promise<string> => {
  const { renderAsync } = await import("docx-preview");
  const content = document.createElement("div");
  const styles = document.createElement("div");
  await renderAsync(bytes, content, styles, {
    inWrapper: true,
    useBase64URL: true,
    ignoreFonts: true,
    breakPages: true,
  });
  stripActiveContent(content);
  const css = [...styles.querySelectorAll("style")]
    .map((style) => style.textContent ?? "")
    .join("\n")
    .replaceAll("<", "\\3c ");
  return `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${WORD_PAGE_POLICY}"><style>body{margin:0;background:#e5e7eb}${css}</style></head><body>${content.innerHTML}</body></html>`;
};
