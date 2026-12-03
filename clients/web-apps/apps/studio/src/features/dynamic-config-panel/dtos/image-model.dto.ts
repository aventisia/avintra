// ─── Image DTOs ───────────────────────────────────────────────────────────

/**
 * Matches ImageRequest on the llmpipeline.
 */
export interface ImageRequestDto {
  provider: string;
  model: string;
  prompt: string;
  /** base64 data URLs; one or more switches the request to editing. */
  reference_images: string[];
  size?: string | null;
  quality?: string | null;

  credential_name?: string | null;

  ref_type: string;
  ref_id: string;
  ref_name: string;
  action: string;
}

/**
 * Matches ImageResponse on the llmpipeline.
 */
export interface ImageResponseDto {
  provider: string;
  model: string;

  /** The single result image as a data URL. */
  output?: string | null;
  mime_type?: string | null;

  status: "completed" | "failed";
  error?: string | null;

  credential_name?: string | null;
  size?: string | null;
  quality?: string | null;
  time_taken?: number | null;

  created_on: string;

  ref_id?: string | null;
  ref_type?: string | null;
  ref_name?: string | null;
  action?: string | null;
}
