import { Textarea } from "@avplatform/ui";
import { buttonVariants } from "@avplatform/ui/buttons";
import { JsonViewer } from "@avplatform/ui/json-viewer";
import { cn } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import { CircleNotchIcon, DownloadSimpleIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import { DCPTabsContent } from "@/features/dynamic-config-panel/components/dcp-tabs/DCPTabsContent";
import { useImageExecute } from "@/features/dynamic-config-panel/hooks/node-test-tab/useImageExecute.hook";
import { filesToDataUrls } from "@/features/dynamic-config-panel/utils/file-to-data-url";
import {
  IMAGE_REFERENCE_LIMIT_MESSAGE,
  IMAGE_REFERENCE_MAX_COUNT,
  IMAGE_REFERENCE_MAX_TOTAL_BYTES,
  IMAGE_REFERENCE_REJECT_MESSAGE,
  imageExtensionFor,
  isSupportedImageReference,
  totalReferenceBytes,
} from "@/features/dynamic-config-panel/utils/image-reference.util";

import ImageReferencePicker from "./ImageReferencePicker";
import { SectionLabel } from "./SectionLabel";
import { TestTabExecuteButton } from "./TestTabExecuteButton";

type ImageReference = {
  file: File;
  dataUrl: string;
};

/** Dedicated test screen for the Image AI agent node. */
const ImageTestContent = ({ formData }: { formData: Record<string, unknown> }) => {
  const configuredPrompt = (formData["Prompt"] as string) ?? "";
  const [prompt, setPrompt] = useState<string>(configuredPrompt);
  const [references, setReferences] = useState<ImageReference[]>([]);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  // Keep the prompt in sync if the node config panel edits it while this screen stays mounted.
  useEffect(() => {
    setPrompt(configuredPrompt);
  }, [configuredPrompt]);

  const { isPending, data, errorMessage, execute } = useImageExecute(formData);
  const imageData = data;

  // Tick the elapsed time while the model works; image models can take a minute.
  useEffect(() => {
    if (!isPending) return;
    setElapsedSeconds(0);
    const startedAt = Date.now();
    const timer = setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => clearInterval(timer);
  }, [isPending]);

  async function addReferences(files: File[]) {
    const unsupported = files.filter((file) => !isSupportedImageReference(file));
    if (unsupported.length > 0) {
      toast.error(IMAGE_REFERENCE_REJECT_MESSAGE);
    }

    const supported = files.filter(isSupportedImageReference);
    const nextFiles = [...references.map((reference) => reference.file), ...supported];
    if (
      nextFiles.length > IMAGE_REFERENCE_MAX_COUNT ||
      totalReferenceBytes(nextFiles) > IMAGE_REFERENCE_MAX_TOTAL_BYTES
    ) {
      toast.error(IMAGE_REFERENCE_LIMIT_MESSAGE);
      return;
    }
    const dataUrls = await filesToDataUrls(supported);
    setReferences((current) => [
      ...current,
      ...supported.map((file, index) => ({ file, dataUrl: dataUrls[index] })),
    ]);
  }

  function removeReference(index: number) {
    setReferences((current) => current.filter((_, itemIndex) => itemIndex !== index));
  }

  return (
    <DCPTabsContent
      tabValue="Test"
      footer={
        <TestTabExecuteButton
          isPending={isPending}
          onExecute={() =>
            execute(
              prompt,
              references.map((reference) => reference.dataUrl),
            )
          }
        />
      }
    >
      <div className="flex flex-col gap-4 p-3">
        <div>
          <SectionLabel>Prompt</SectionLabel>
          <Textarea
            rows={4}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Describe the image to generate, or how the reference images should change…"
            className="resize-none"
          />
        </div>

        <div>
          <SectionLabel>Reference images (optional)</SectionLabel>
          <ImageReferencePicker
            references={references}
            onFilesSelected={addReferences}
            onRemove={removeReference}
          />
          <p className="text-muted-foreground text-2xs mt-1.5">
            {references.length === 0
              ? "No reference images — the prompt alone generates a new image."
              : "With one or more reference images the node edits them instead of generating a new image."}
          </p>
        </div>

        <div>
          <SectionLabel>Result</SectionLabel>
          <div className="border-border/50 overflow-hidden rounded-lg border">
            {isPending ? (
              <div className="text-muted-foreground flex flex-col items-center justify-center gap-2 p-8 text-xs">
                <CircleNotchIcon className="h-5 w-5 animate-spin" />
                <span>Generating image… {elapsedSeconds}s</span>
              </div>
            ) : errorMessage ? (
              <div className="bg-destructive/10 text-destructive flex items-start gap-2 p-3 text-sm">
                <WarningCircleIcon className="mt-0.5 h-4 w-4 shrink-0" />
                {errorMessage}
              </div>
            ) : imageData?.output ? (
              <div className="flex flex-col gap-3 p-3">
                <img
                  src={imageData.output}
                  alt="Generated result"
                  className="border-border/50 max-h-80 w-auto self-start rounded-md border"
                />
                <a
                  href={imageData.output}
                  download={`image-ai.${imageExtensionFor(imageData.mime_type)}`}
                  className={cn(buttonVariants({ variant: "outline", size: "sm" }), "self-start")}
                >
                  <DownloadSimpleIcon className="mr-2 h-4 w-4" />
                  Download
                </a>
              </div>
            ) : (
              <div className="text-muted-foreground flex items-center justify-center p-8 text-xs">
                The image will appear here after execution
              </div>
            )}
          </div>
        </div>

        {imageData && (
          <details className="border-border/50 rounded-lg border">
            <summary className="cursor-pointer p-2 text-xs font-medium select-none">
              Raw response
            </summary>
            <JsonViewer
              jsonData={JSON.stringify(imageData)}
              enableValueClipboard
              className="max-h-80"
            />
          </details>
        )}
      </div>
    </DCPTabsContent>
  );
};

export default ImageTestContent;
