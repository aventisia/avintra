import { Input } from "@avplatform/ui";
import { cn } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import { ImageSquareIcon, LinkSimpleIcon, XIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { useDropzone } from "react-dropzone";

import {
  IMAGE_REFERENCE_REJECT_MESSAGE,
  validateImageReferenceUrl,
} from "@/features/dynamic-config-panel/utils/image-reference.util";

export type ImageReferenceItem = {
  id: string;
  name: string;
  /** Sent to the API: a data URL for picked files, the https URL for remote references. */
  source: string;
  /** Shown in the picker: a data URL for picked files, the remote URL otherwise. */
  previewUrl?: string;
};

const ImageReferencePicker = ({
  references,
  onFilesSelected,
  onUrlAdd,
  onRemove,
}: {
  references: ImageReferenceItem[];
  onFilesSelected: (files: File[]) => void;
  onUrlAdd: (url: string) => void;
  onRemove: (index: number) => void;
}) => {
  const [urlValue, setUrlValue] = useState("");

  const handleAddUrl = () => {
    const error = validateImageReferenceUrl(urlValue);
    if (error) {
      toast.error(error);
      return;
    }
    const trimmed = urlValue.trim();
    if (!trimmed) return;
    onUrlAdd(trimmed);
    setUrlValue("");
  };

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

      <div>
        <Input
          value={urlValue}
          onChange={(event) => setUrlValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              handleAddUrl();
            }
          }}
          placeholder="Paste an https:// image URL, press Enter"
          aria-label="Reference image URL"
          fieldSize="sm"
        />
        <p className="text-muted-foreground text-2xs mt-1">
          Paste a URL and press Enter; picked files become tags too.
        </p>
      </div>

      {references.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {references.map((reference, index) => (
            <div
              key={reference.id}
              className="border-border/50 bg-surface flex max-w-full items-center gap-2 rounded-md border p-1.5"
            >
              {reference.previewUrl ? (
                <img
                  src={reference.previewUrl}
                  alt={reference.name}
                  className="h-12 w-12 rounded object-cover"
                />
              ) : (
                <span className="grid h-12 w-12 place-items-center rounded bg-sunken">
                  <LinkSimpleIcon className="text-muted-foreground size-5" />
                </span>
              )}
              <span className="min-w-0 max-w-40 truncate text-xs" title={reference.name}>
                {reference.name}
              </span>
              <button
                type="button"
                onClick={() => onRemove(index)}
                aria-label={`Remove ${reference.name}`}
                className="bg-surface rounded-full p-0.5 shadow"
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
