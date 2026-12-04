import { Textarea } from "@avplatform/ui";
import { buttonVariants } from "@avplatform/ui/buttons";
import { JsonViewer } from "@avplatform/ui/json-viewer";
import { cn } from "@avplatform/ui/lib";
import { axiosInstance } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import { CircleNotchIcon, DownloadSimpleIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import { getVideoOptionsResponse } from "@/features/dynamic-config-panel/apis/llm-pipelines-apis";
import { DCPTabsContent } from "@/features/dynamic-config-panel/components/dcp-tabs/DCPTabsContent";
import { useVideoJob } from "@/features/dynamic-config-panel/hooks/node-test-tab/useVideoJob.hook";
import { getModelConfig } from "@/features/dynamic-config-panel/utils/ai-node-config-helper";
import { filesToDataUrls } from "@/features/dynamic-config-panel/utils/file-to-data-url";
import {
  IMAGE_REFERENCE_REJECT_MESSAGE,
  isSupportedImageReference,
} from "@/features/dynamic-config-panel/utils/image-reference.util";
import { getStudioSpaceHeaders } from "@/utils/space-headers";

import ImageReferencePicker, { ImageReferenceItem } from "./ImageReferencePicker";
import { SectionLabel } from "./SectionLabel";
import { TestTabExecuteButton } from "./TestTabExecuteButton";

/** Dedicated test screen for the Video AI agent node. */
const VideoTestContent = ({ formData }: { formData: Record<string, unknown> }) => {
  const configuredPrompt = (formData["Prompt"] as string) ?? "";
  const [prompt, setPrompt] = useState<string>(configuredPrompt);
  const [reference, setReference] = useState<ImageReferenceItem | null>(null);
  const [supportsStartImage, setSupportsStartImage] = useState(true);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);

  const {
    isPending,
    errorMessage,
    elapsedSeconds,
    status,
    content,
    buildPayload,
    execute,
    cancel,
  } = useVideoJob(formData);

  useEffect(() => {
    setPrompt(configuredPrompt);
  }, [configuredPrompt]);

  const modelConfigData = getModelConfig(formData);
  useEffect(() => {
    const provider = modelConfigData?.config.provider as string | undefined;
    const model = modelConfigData?.config.model as string | undefined;
    if (!provider || !model) return;
    getVideoOptionsResponse(provider, model)
      .then((res) => setSupportsStartImage(res.supports_start_image))
      .catch(() => null);
  }, [modelConfigData?.config.provider, modelConfigData?.config.model]);

  const startImage = reference?.source ?? null;
  // Duration/aspect/quality resolve from the node config; the Input viewer shows the exact payload.
  const previewPayload = buildPayload(prompt, startImage);

  useEffect(() => {
    if (!content?.file_url) {
      setVideoUrl(null);
      return;
    }
    let revoked = false;
    let objectUrl: string | null = null;
    // IMPORTANT NOTE: the model service returns a storage path; the clip must
    // be fetched through the workspace download endpoint with space headers.
    const downloadUrl = `${import.meta.env.VITE_WORKSPACE_API_PATH}/file/download?fileUrl=${encodeURIComponent(content.file_url)}`;
    axiosInstance
      .get(downloadUrl, {
        responseType: "blob",
        timeout: 5 * 60000,
        headers: getStudioSpaceHeaders(),
      })
      .then((res) => {
        if (revoked) return;
        objectUrl = URL.createObjectURL(res.data as Blob);
        setVideoUrl(objectUrl);
      })
      .catch(() => toast.error("The finished clip could not be downloaded."));
    return () => {
      revoked = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [content?.file_url]);

  async function addReference(files: File[]) {
    const file = files[0];
    if (!file) return;
    if (!isSupportedImageReference(file)) {
      toast.error(IMAGE_REFERENCE_REJECT_MESSAGE);
      return;
    }
    const [dataUrl] = await filesToDataUrls([file]);
    setReference({
      id: crypto.randomUUID(),
      name: file.name,
      source: dataUrl,
      previewUrl: dataUrl,
    });
  }

  return (
    <DCPTabsContent
      tabValue="Test"
      footer={
        isPending ? (
          <button
            type="button"
            onClick={cancel}
            className={cn(buttonVariants({ variant: "outline", size: "sm" }))}
          >
            Cancel
          </button>
        ) : (
          <TestTabExecuteButton
            isPending={isPending}
            onExecute={() => execute(prompt, startImage)}
          />
        )
      }
    >
      <div className="flex flex-col gap-4 p-3">
        <div>
          <SectionLabel>Prompt</SectionLabel>
          <Textarea
            rows={4}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Describe the clip to generate…"
            className="resize-none"
          />
        </div>

        {supportsStartImage && (
          <div>
            <SectionLabel>Start image (optional)</SectionLabel>
            <ImageReferencePicker
              references={reference ? [reference] : []}
              onFilesSelected={addReference}
              onUrlAdd={(url) => setReference({ id: crypto.randomUUID(), name: url, source: url })}
              onRemove={() => setReference(null)}
            />
          </div>
        )}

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
                <span>
                  {status?.stage ?? "queued"}… {elapsedSeconds}s
                  {typeof status?.progress === "number" ? ` · ${status.progress}%` : ""}
                </span>
              </div>
            ) : errorMessage ? (
              <div className="bg-destructive/10 text-destructive flex items-start gap-2 p-3 text-sm">
                <WarningCircleIcon className="mt-0.5 h-4 w-4 shrink-0" />
                {errorMessage}
              </div>
            ) : videoUrl ? (
              <div className="flex flex-col gap-3 p-3">
                <video src={videoUrl} controls className="max-h-80 w-full rounded-md border" />
                <a
                  href={videoUrl}
                  download="video-ai.mp4"
                  className={cn(buttonVariants({ variant: "outline", size: "sm" }), "self-start")}
                >
                  <DownloadSimpleIcon className="mr-2 h-4 w-4" />
                  Download
                </a>
              </div>
            ) : (
              <div className="text-muted-foreground flex items-center justify-center p-8 text-xs">
                The result will appear here after execution
              </div>
            )}
          </div>
        </div>

        {content && (
          <details className="border-border/50 rounded-lg border">
            <summary className="cursor-pointer p-2 text-xs font-medium select-none">
              Raw response
            </summary>
            <JsonViewer
              jsonData={JSON.stringify(content, null, 2)}
              enableValueClipboard
              className="max-h-80"
            />
          </details>
        )}
      </div>
    </DCPTabsContent>
  );
};

export default VideoTestContent;
