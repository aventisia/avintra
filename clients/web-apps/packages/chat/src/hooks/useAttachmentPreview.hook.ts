import { useEffect, useState } from "react";

import {
  type AttachmentPreview,
  type PreviewableAttachment,
  buildAttachmentPreview,
} from "../utils/attachment-preview.util";

/** Builds the preview of an attachment for as long as the component using it stays mounted. */
export const useAttachmentPreview = (attachment: PreviewableAttachment) => {
  const [preview, setPreview] = useState<AttachmentPreview | null>(null);
  const [hasFailed, setHasFailed] = useState(false);

  useEffect(() => {
    let isCancelled = false;
    let built: AttachmentPreview | null = null;
    buildAttachmentPreview(attachment)
      .then((result) => {
        if (isCancelled) return result.release();
        built = result;
        setPreview(result);
      })
      .catch(() => {
        if (!isCancelled) setHasFailed(true);
      });
    return () => {
      isCancelled = true;
      built?.release();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return { preview, isLoading: !preview && !hasFailed };
};
