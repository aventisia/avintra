import { cn } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import { ImageSquareIcon, XIcon } from "@phosphor-icons/react";
import { useDropzone } from "react-dropzone";

import { IMAGE_REFERENCE_REJECT_MESSAGE } from "@/features/dynamic-config-panel/utils/image-reference.util";

type ImageReference = {
  file: File;
  /** Read once on selection; also used as the thumbnail source. */
  dataUrl: string;
};

const ImageReferencePicker = ({
  references,
  onFilesSelected,
  onRemove,
}: {
  references: ImageReference[];
  onFilesSelected: (files: File[]) => void;
  onRemove: (index: number) => void;
}) => {
  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    accept: {
      "image/png": [".png"],
      "image/jpeg": [".jpg", ".jpeg"],
      "image/webp": [".webp"],
    },
    multiple: true,
    onDrop: (accepted) => {
      if (accepted.length > 0) onFilesSelected(accepted);
    },
    onDropRejected: () => toast.error(IMAGE_REFERENCE_REJECT_MESSAGE),
  });

  return (
    <div className="flex flex-col gap-2">
      <div
        {...getRootProps()}
        className={cn(
          "flex h-24 cursor-pointer items-center justify-center rounded-lg border-2 border-dashed p-3 transition-colors",
          isDragActive
            ? "border-primary bg-primary/5"
            : "border-line-strong hover:border-primary hover:bg-primary/5",
        )}
      >
        <input {...getInputProps()} />
        <div className="flex flex-col items-center gap-1">
          <ImageSquareIcon className="text-muted-foreground size-6 opacity-50" />
          <span className="text-ink-2 text-sm">
            {isDragActive ? "Drop images here..." : "Drag & Drop images, or click to choose"}
          </span>
          <span className="text-muted-foreground text-2xs">Supported formats: PNG, JPEG, WebP</span>
        </div>
      </div>

      {references.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {references.map((reference, index) => (
            <div key={`${reference.file.name}-${index}`} className="relative">
              <img
                src={reference.dataUrl}
                alt={reference.file.name}
                className="border-border/50 h-16 w-16 rounded-md border object-cover"
              />
              <button
                type="button"
                onClick={() => onRemove(index)}
                aria-label={`Remove ${reference.file.name}`}
                className="bg-surface absolute -top-1.5 -right-1.5 rounded-full p-0.5 shadow"
              >
                <XIcon className="h-3 w-3" />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default ImageReferencePicker;
