import { useEffect, useState } from "react";

import {
  type OfficeKind,
  type OfficePreviewData,
  dataUrlToBytes,
  readOfficePreview,
} from "../utils/office-preview.util";

type OfficePreviewState =
  { status: "loading" } | { status: "error" } | { status: "ready"; data: OfficePreviewData };

/** Reads the Office file at a `data:` URL for its preview; a file that cannot be read gives `error`. */
export const useOfficePreview = (url: string, kind: OfficeKind) => {
  const [result, setResult] = useState<{ url: string; data: OfficePreviewData | null }>();

  useEffect(() => {
    let isCancelled = false;
    const load = async () => {
      try {
        const bytes = dataUrlToBytes(url);
        if (!bytes) throw new Error("The file is not readable here.");
        const data = await readOfficePreview(bytes, kind);
        if (!isCancelled) setResult({ url, data });
      } catch {
        if (!isCancelled) setResult({ url, data: null });
      }
    };
    void load();
    return () => {
      isCancelled = true;
    };
  }, [url, kind]);

  const state: OfficePreviewState =
    result?.url !== url
      ? { status: "loading" }
      : result.data
        ? { status: "ready", data: result.data }
        : { status: "error" };
  return state;
};
