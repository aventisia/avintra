import { useEffect, useState } from "react";

import { type ChatSlideSource } from "../components/ChatFilePreview";

/** Loads one slide once `isNear` is true and gives its picture URL, `failed`, or null while it loads. */
export const useSlidePicture = (
  { artifactId, loadSlide }: ChatSlideSource,
  number: number,
  isNear: boolean,
) => {
  const [picture, setPicture] = useState<string | "failed" | null>(null);

  useEffect(() => {
    if (!isNear) return;
    let isCancelled = false;
    let objectUrl: string | null = null;
    loadSlide(artifactId, number)
      .then((blob) => {
        if (isCancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setPicture(objectUrl);
      })
      .catch(() => !isCancelled && setPicture("failed"));
    return () => {
      isCancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [isNear, artifactId, loadSlide, number]);

  return picture;
};
