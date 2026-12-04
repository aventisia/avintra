import { toast } from "@avplatform/ui/sonner";
import { useEffect, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";

import {
  cancelVideoResponse,
  getVideoContentResponse,
  getVideoStatusResponse,
  startVideoResponse,
} from "@/features/dynamic-config-panel/apis/llm-pipelines-apis";
import { useDynamicConfigPanelStore } from "@/features/dynamic-config-panel/stores/dcp-store";
import { useVideoJobStore } from "@/features/dynamic-config-panel/stores/video-job.store";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { getModelConfig } from "../../utils/ai-node-config-helper";
import {
  IMAGE_EMPTY_PROMPT_MESSAGE,
  isDataUrlReference,
  validateImageReferenceUrl,
} from "../../utils/image-reference.util";

const TERMINAL = new Set(["completed", "failed", "expired", "cancelled"]);

/** Owns Video AI test execution: start, poll every 5s, enforce wait limit, cancel, resume per node. */
export function useVideoJob(formData: Record<string, unknown>) {
  const { currentFlow } = useCurrentFlowStore(useShallow((s) => ({ currentFlow: s.currentFlow })));
  const nodeId = useDynamicConfigPanelStore((s) => s.nodeId ?? "");
  const nodeKey = `${currentFlow.id}::${nodeId || (formData["__nodeName"] as string) || "video"}`;
  const entry = useVideoJobStore((s) => s.jobs[nodeKey]);
  const { jobId, status, content } = entry ?? { jobId: null, status: null, content: null };
  const [isPending, setIsPending] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const pollTokenRef = useRef(0);

  // IMPORTANT NOTE: closing the Test tab or panel must not stop the run, so an
  // in-progress job resumes polling when its node reopens instead of resetting.
  // Each poll run carries a token; unmount, node switch, or cancel invalidates
  // the token so a reopened tab never runs two polls and cancel cannot resurrect.
  const pollRef = useRef<
    (jobId: string, token: number, guard?: { cancelled: boolean }) => Promise<void>
  >(async () => {});
  useEffect(() => {
    if (jobId && !content && status && !TERMINAL.has(status.stage)) {
      const guard = { cancelled: false };
      const token = ++pollTokenRef.current;
      setIsPending(true);
      startTimer();
      pollRef.current(jobId, token, guard);
      return () => {
        guard.cancelled = true;
        if (timerRef.current) clearInterval(timerRef.current);
        timerRef.current = null;
      };
    }
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
      timerRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nodeKey]);

  const timeoutMinutes = Number(formData["TimeoutMinutes"] ?? 10) || 10;

  function stopTimer() {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = null;
  }

  function startTimer() {
    stopTimer();
    setElapsedSeconds(0);
    const startedAt = Date.now();
    timerRef.current = setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
  }

  async function poll(activeJobId: string, token: number, guard?: { cancelled: boolean }) {
    const deadline = Date.now() + timeoutMinutes * 60000;
    const isCancelled = () => guard?.cancelled || token !== pollTokenRef.current;
    for (;;) {
      if (isCancelled()) return;
      if (Date.now() > deadline) {
        setErrorMessage(
          `The video was not ready within ${timeoutMinutes} minutes. The provider job may still finish and be billed.`,
        );
        setIsPending(false);
        stopTimer();
        return;
      }
      try {
        const next = await getVideoStatusResponse(activeJobId);
        if (isCancelled()) return;
        useVideoJobStore.getState().setStatus(nodeKey, next);
        if (next.stage === "completed") {
          const collected = await getVideoContentResponse(activeJobId);
          if (isCancelled()) return;
          useVideoJobStore.getState().setContent(nodeKey, collected);
          setIsPending(false);
          stopTimer();
          return;
        }
        if (TERMINAL.has(next.stage)) {
          setErrorMessage(next.error ?? "The video request failed.");
          setIsPending(false);
          stopTimer();
          return;
        }
      } catch (e) {
        if (isCancelled()) return;
        setErrorMessage(e instanceof Error ? e.message : "The video request failed.");
        setIsPending(false);
        stopTimer();
        return;
      }
      await new Promise((r) => setTimeout(r, 5000));
      if (isCancelled()) return;
    }
  }
  pollRef.current = poll;

  /** Duration/aspect/quality come from the node config, like Image reads ImageSize/ImageQuality. */
  function readConfiguredVideoOptions(): {
    duration: string | null;
    shape: string | null;
    quality: string | null;
  } {
    const raw = formData["VideoOptions"] as
      { duration?: string | number; shape?: string; quality?: string } | undefined;
    const durationRaw = raw?.duration;
    const duration =
      durationRaw == null || String(durationRaw).trim() === "" ? null : String(durationRaw).trim();
    const shapeRaw = (raw?.shape || "").trim();
    const qualityRaw = (raw?.quality || "").trim();
    return {
      duration,
      shape: !shapeRaw || shapeRaw === "auto" ? null : shapeRaw,
      quality: !qualityRaw || qualityRaw === "auto" ? null : qualityRaw,
    };
  }

  function buildPayload(prompt: string, startImage: string | null) {
    const modelConfigData = getModelConfig(formData);
    if (!modelConfigData) return null;
    const opts = readConfiguredVideoOptions();
    return {
      provider: modelConfigData.config.provider,
      model: modelConfigData.config.model,
      prompt: prompt.trim(),
      start_image: startImage,
      duration: opts.duration,
      shape: opts.shape,
      quality: opts.quality,
      credential_name: modelConfigData.config.credential_name?.trim() || null,
      ref_id: currentFlow.id,
      ref_name: currentFlow.name,
      ref_type: "Agent",
      action: "AgentExecution",
    };
  }

  async function execute(prompt: string, startImage: string | null) {
    if (!prompt.trim()) {
      toast.error(IMAGE_EMPTY_PROMPT_MESSAGE);
      return;
    }
    if (startImage && !isDataUrlReference(startImage)) {
      const invalid = validateImageReferenceUrl(startImage);
      if (invalid) {
        toast.error(invalid);
        return;
      }
    }
    const payload = buildPayload(prompt, startImage);
    if (!payload) {
      toast.error("Model configuration is missing");
      return;
    }
    const token = ++pollTokenRef.current;
    setErrorMessage(null);
    useVideoJobStore.getState().setContent(nodeKey, null);
    setIsPending(true);
    startTimer();
    try {
      const started = await startVideoResponse(payload);
      if (token !== pollTokenRef.current) return;
      useVideoJobStore.getState().setJob(nodeKey, started.job_id, started);
      await poll(started.job_id, token);
    } catch (e) {
      if (token !== pollTokenRef.current) return;
      setErrorMessage(e instanceof Error ? e.message : "The video request failed.");
      setIsPending(false);
      stopTimer();
    }
  }

  async function cancel() {
    pollTokenRef.current++;
    stopTimer();
    if (jobId) {
      try {
        await cancelVideoResponse(jobId);
      } catch {
        // Stop-the-wait only; ignore cancel errors.
      }
    }
    setIsPending(false);
    setErrorMessage(null);
    useVideoJobStore.getState().clear(nodeKey);
  }

  return {
    isPending,
    errorMessage,
    elapsedSeconds,
    status,
    content,
    jobId,
    buildPayload,
    execute,
    cancel,
  };
}
