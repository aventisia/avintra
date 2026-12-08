// ─── Image DTOs ───────────────────────────────────────────────────────────

/**
 * Matches ImageRequest on the llmpipeline.
 */
export interface ImageRequestDto {
  provider: string;
  model: string;
  prompt: string;
  /** Data URLs for picked files, or https:// URLs fetched server-side. */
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

  /** The first result image as a data URL, when the response carries one. */
  output?: string | null;
  mime_type?: string | null;
  /** The model's text answer, when the prompt asks a question instead of drawing. */
  text?: string | null;

  status: "completed" | "failed";
  error?: string | null;

  credential_name?: string | null;
  size?: string | null;
  quality?: string | null;
  /** Tokens in the prompt and reference images, when the provider reports them. */
  input_tokens?: number | null;
  /** Tokens in the returned text and image, when the provider reports them. */
  output_tokens?: number | null;
  time_taken?: number | null;

  created_on: string;

  ref_id?: string | null;
  ref_type?: string | null;
  ref_name?: string | null;
  action?: string | null;
}
