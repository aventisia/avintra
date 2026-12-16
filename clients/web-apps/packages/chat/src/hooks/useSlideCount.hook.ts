import { useEffect, useState } from "react";

import { type ChatSlideSource } from "../components/ChatFilePreview";

type SlideCountState =
  { status: "loading" } | { status: "error" } | { status: "ready"; count: number };

/** Asks for how many slide pictures the deck has; any failure, or a deck with no slides, gives `error`. */
export const useSlideCount = ({ artifactId, loadCount }: ChatSlideSource) => {
  const [result, setResult] = useState<{ artifactId: string; count: number }>();

  useEffect(() => {
    let isCancelled = false;
    loadCount(artifactId)
      .then((count) => !isCancelled && setResult({ artifactId, count }))
      .catch(() => !isCancelled && setResult({ artifactId, count: 0 }));
    return () => {
      isCancelled = true;
    };
  }, [artifactId, loadCount]);

  const state: SlideCountState =
    result?.artifactId !== artifactId
      ? { status: "loading" }
      : result.count > 0
        ? { status: "ready", count: result.count }
        : { status: "error" };
  return state;
};
