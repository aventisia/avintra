import { Textarea } from "@avplatform/ui";
import { buttonVariants } from "@avplatform/ui/buttons";
import { JsonViewer } from "@avplatform/ui/json-viewer";
import { cn } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import { CircleNotchIcon, DownloadSimpleIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import { DCPTabsContent } from "@/features/dynamic-config-panel/components/dcp-tabs/DCPTabsContent";
import { ImageResponseDto } from "@/features/dynamic-config-panel/dtos/image-model.dto";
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

import ImageReferencePicker, { ImageReferenceItem } from "./ImageReferencePicker";
import { SectionLabel } from "./SectionLabel";
import { TestTabExecuteButton } from "./TestTabExecuteButton";

type ReferenceWithBytes = ImageReferenceItem & { bytes: number };

/** Dedicated test screen for the Image AI agent node. */
const ImageTestContent = ({ formData }: { formData: Record<string, unknown> }) => {
  const configuredPrompt = (formData["Prompt"] as string) ?? "";
  const [prompt, setPrompt] = useState<string>(configuredPrompt);
  const [references, setReferences] = useState<ReferenceWithBytes[]>([]);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  // Keep the prompt in sync if the node config panel edits it while this screen stays mounted.
  useEffect(() => {
    setPrompt(configuredPrompt);
  }, [configuredPrompt]);

  const { isPending, data, errorMessage, buildPayload, execute } = useImageExecute(formData);
  const imageData = data as ImageResponseDto | undefined;
  const referenceSources = references.map((reference) => reference.source);
  // Use the same builder Execute uses, so the input viewer cannot drift from the request.
  const previewPayload = buildPayload(prompt, referenceSources);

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
    if (supported.length === 0) return;

    const nextCount = references.length + supported.length;
    const nextBytes =
      references.reduce((total, reference) => total + reference.bytes, 0) +
      totalReferenceBytes(supported);
    if (nextCount > IMAGE_REFERENCE_MAX_COUNT || nextBytes > IMAGE_REFERENCE_MAX_TOTAL_BYTES) {
      toast.error(IMAGE_REFERENCE_LIMIT_MESSAGE);
      return;
    }

    const dataUrls = await filesToDataUrls(supported);
    setReferences((current) => [
      ...current,
      ...supported.map((file, index) => ({
        id: crypto.randomUUID(),
        name: file.name,
        source: dataUrls[index],
        previewUrl: dataUrls[index],
        bytes: file.size,
      })),
    ]);
  }

  function addReferenceUrl(url: string) {
    if (references.length >= IMAGE_REFERENCE_MAX_COUNT) {
      toast.error(IMAGE_REFERENCE_LIMIT_MESSAGE);
      return;
    }
    setReferences((current) => [
      ...current,
      {
        id: crypto.randomUUID(),
        name: url,
        source: url,
        bytes: 0,
      },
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
          onExecute={() => execute(prompt, referenceSources)}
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
            placeholder="Describe what to create, ask or change…"
            className="resize-none"
          />
        </div>

        <div>
          <SectionLabel>Reference images (optional)</SectionLabel>
          <ImageReferencePicker
            references={references}
            onFilesSelected={addReferences}
            onUrlAdd={addReferenceUrl}
            onRemove={removeReference}
          />
          <p className="text-muted-foreground text-2xs mt-1.5">
            {references.length === 0
              ? "No reference images — the prompt runs on its own."
              : "The model works on the reference images following the prompt."}
          </p>
        </div>

        <details className="border-border/50 rounded-lg border">
          <summary className="cursor-pointer p-2 text-xs font-medium select-none">Input</summary>
          <div className="border-border/50 border-t">
            <JsonViewer
              jsonData={JSON.stringify(previewPayload ?? {}, null, 2)}
              enableValueClipboard
              className="min-h-40"
            />
          </div>
        </details>

        <div>
          <SectionLabel>Result</SectionLabel>
          <div className="border-border/50 overflow-hidden rounded-lg border">
            {isPending ? (
              <div className="text-muted-foreground flex flex-col items-center justify-center gap-2 p-8 text-xs">
                <CircleNotchIcon className="h-5 w-5 animate-spin" />
                <span>Working… {elapsedSeconds}s</span>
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
                {imageData.text && <p className="text-sm whitespace-pre-wrap">{imageData.text}</p>}
              </div>
            ) : imageData?.text ? (
              <p className="p-3 text-sm whitespace-pre-wrap">{imageData.text}</p>
            ) : (
              <div className="text-muted-foreground flex items-center justify-center p-8 text-xs">
                The result will appear here after execution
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
              jsonData={JSON.stringify(imageData, null, 2)}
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
