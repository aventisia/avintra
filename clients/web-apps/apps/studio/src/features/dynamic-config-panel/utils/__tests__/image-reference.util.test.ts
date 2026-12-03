import { describe, expect, it } from "vitest";

import {
  IMAGE_REFERENCE_MAX_COUNT,
  IMAGE_REFERENCE_MAX_TOTAL_BYTES,
  IMAGE_REFERENCE_MIME_TYPES,
  imageExtensionFor,
  isSupportedImageReference,
  totalReferenceBytes,
  trimImageErrorToFirstSentence,
} from "../image-reference.util";

function imageFile(type: string, size = 1): File {
  const file = new File([new Uint8Array([1])], "reference", { type });
  Object.defineProperty(file, "size", { value: size });
  return file;
}

describe("isSupportedImageReference", () => {
  it("accepts the common web image types", () => {
    for (const mimeType of IMAGE_REFERENCE_MIME_TYPES) {
      expect(isSupportedImageReference(imageFile(mimeType))).toBe(true);
    }
  });

  it("rejects other image types", () => {
    expect(isSupportedImageReference(imageFile("image/gif"))).toBe(false);
    expect(isSupportedImageReference(imageFile("image/tiff"))).toBe(false);
    expect(isSupportedImageReference(imageFile("application/pdf"))).toBe(false);
  });
});

describe("imageExtensionFor", () => {
  it("maps the result MIME type to a download extension", () => {
    expect(imageExtensionFor("image/png")).toBe("png");
    expect(imageExtensionFor("image/jpeg")).toBe("jpg");
    expect(imageExtensionFor("image/webp")).toBe("webp");
    expect(imageExtensionFor(null)).toBe("png");
  });
});

describe("reference caps", () => {
  it("caps at 4 references and 10 MB total", () => {
    expect(IMAGE_REFERENCE_MAX_COUNT).toBe(4);
    expect(IMAGE_REFERENCE_MAX_TOTAL_BYTES).toBe(10 * 1024 * 1024);
  });

  it("totals picked file sizes", () => {
    expect(totalReferenceBytes([imageFile("image/png", 10), imageFile("image/jpeg", 20)])).toBe(30);
  });
});

describe("trimImageErrorToFirstSentence", () => {
  it("keeps the actionable sentence first", () => {
    expect(
      trimImageErrorToFirstSentence(
        "You exceeded your current quota, please check your plan and billing details. For more information visit https://example.com.",
      ),
    ).toBe("You exceeded your current quota, please check your plan and billing details.");
  });

  it("unwraps quota JSON blobs", () => {
    expect(
      trimImageErrorToFirstSentence(
        JSON.stringify({
          error: { message: "Insufficient quota. Please try again later. Extra context." },
        }),
      ),
    ).toBe("Insufficient quota.");
  });
});
