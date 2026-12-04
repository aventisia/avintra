import { describe, expect, it } from "vitest";

import { useVideoJobStore } from "@/features/dynamic-config-panel/stores/video-job.store";

describe("video-job.store", () => {
  it("keeps one active job per node", () => {
    const s = useVideoJobStore.getState();
    s.setJob("flow::node-a", "job-a", {
      job_id: "job-a",
      stage: "generating",
      provider: "openai",
      model: "sora-2",
    });
    s.setJob("flow::node-b", "job-b", {
      job_id: "job-b",
      stage: "queued",
      provider: "openai",
      model: "sora-2",
    });
    expect(useVideoJobStore.getState().jobs["flow::node-a"]?.jobId).toBe("job-a");
    expect(useVideoJobStore.getState().jobs["flow::node-b"]?.jobId).toBe("job-b");
    s.setStatus("flow::node-a", {
      job_id: "job-a",
      stage: "completed",
      provider: "openai",
      model: "sora-2",
    });
    s.setContent("flow::node-a", {
      job_id: "job-a",
      file_url: "/file/download?fileUrl=x.mp4",
      mime_type: "video/mp4",
      provider: "openai",
      model: "sora-2",
    });
    expect(useVideoJobStore.getState().jobs["flow::node-a"]?.content?.file_url).toContain("x.mp4");
    expect(useVideoJobStore.getState().jobs["flow::node-b"]?.content).toBeNull();
    s.clear("flow::node-a");
    expect(useVideoJobStore.getState().jobs["flow::node-a"]).toBeUndefined();
    expect(useVideoJobStore.getState().jobs["flow::node-b"]?.jobId).toBe("job-b");
    s.clear();
    expect(Object.keys(useVideoJobStore.getState().jobs)).toHaveLength(0);
  });
});
