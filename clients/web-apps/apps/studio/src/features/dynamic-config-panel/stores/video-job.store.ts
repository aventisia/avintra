import { create } from "zustand";

import { VideoJobContentDto, VideoJobStatusDto } from "../dtos/video-model.dto";

type NodeVideoState = {
  jobId: string | null;
  status: VideoJobStatusDto | null;
  content: VideoJobContentDto | null;
};

type VideoJobState = {
  jobs: Record<string, NodeVideoState>;
  setJob: (nodeKey: string, jobId: string, status: VideoJobStatusDto | null) => void;
  setStatus: (nodeKey: string, status: VideoJobStatusDto | null) => void;
  setContent: (nodeKey: string, content: VideoJobContentDto | null) => void;
  clear: (nodeKey?: string) => void;
};

const empty: NodeVideoState = { jobId: null, status: null, content: null };

const useVideoJobStore = create<VideoJobState>((set) => ({
  jobs: {},
  setJob: (nodeKey, jobId, status) =>
    set((s) => ({ jobs: { ...s.jobs, [nodeKey]: { jobId, status, content: null } } })),
  setStatus: (nodeKey, status) =>
    set((s) => ({ jobs: { ...s.jobs, [nodeKey]: { ...(s.jobs[nodeKey] ?? empty), status } } })),
  setContent: (nodeKey, content) =>
    set((s) => ({ jobs: { ...s.jobs, [nodeKey]: { ...(s.jobs[nodeKey] ?? empty), content } } })),
  clear: (nodeKey) =>
    set((s) => {
      if (!nodeKey) return { jobs: {} };
      const next = { ...s.jobs };
      delete next[nodeKey];
      return { jobs: next };
    }),
}));

export { useVideoJobStore };
