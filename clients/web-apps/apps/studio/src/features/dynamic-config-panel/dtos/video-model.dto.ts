// ─── Video DTOs ───────────────────────────────────────────────────────────

export type VideoJobStage =
  "queued" | "generating" | "completed" | "failed" | "cancelled" | "expired";

export interface VideoOptionsDto {
  durations: string[];
  shapes: string[];
  qualities: string[];
  supports_start_image: boolean;
}

export interface VideoStartRequestDto {
  provider: string;
  model: string;
  prompt: string;
  start_image?: string | null;
  duration?: string | null;
  shape?: string | null;
  quality?: string | null;
  credential_name?: string | null;
  ref_type: string;
  ref_id: string;
  ref_name: string;
  action: string;
}

export interface VideoJobStatusDto {
  job_id: string;
  stage: VideoJobStage;
  progress?: number | null;
  provider: string;
  model: string;
  error?: string | null;
}

export interface VideoJobContentDto {
  job_id: string;
  file_url: string;
  mime_type: string;
  provider: string;
  model: string;
}
