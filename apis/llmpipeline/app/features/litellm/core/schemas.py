# Dedicated request/response DTOs for the LLM Providers v2 feature (LiteLLM).
#
# IMPORTANT: These schemas are intentionally self-contained and MUST NOT import from
# the legacy `app.features.llm_providers.llm_providers_schemas` module. Keeping the
# provider-specific contracts isolated here allows future changes (routing, fallback,
# usage tracking, rate limiting, provider-specific options) without impacting existing
# integrations.
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .legacy_byok import LegacyByokWarningModel


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


# Provider name accepted by this feature. Extensible: add new providers here.
ProviderLiteral = Literal[
    "openai",
    "azure",
    "anthropic",
    "gemini",
    "ollama",
    "openrouter",
    "deepinfra",
    "elevenlabs",
]


class ProviderCapability(str, Enum):
    TEXT = "text"
    EMBEDDING = "embedding"
    TTS = "tts"
    STT = "stt"
    IMAGE_GENERATION = "image_generation"
    IMAGE_EDIT = "image_edit"
    VIDEO_GENERATION = "video_generation"
    MODERATION = "moderation"
    OCR = "ocr"
    REALTIME = "realtime"
    RERANK = "rerank"
    DECISIONS = "decisions"
    RESPONSES = "responses"
    SEARCH = "search"
    VECTOR_STORE = "vector_store"


class V2ChatMessage(BaseModel):
    """A single chat message. Supports OpenAI-style roles plus Anthropic 'model' role."""

    role: Literal["system", "developer", "user", "assistant", "model"]
    content: str


class ToolAction(BaseModel):
    action: str
    approval: Literal["auto", "human"]


class ToolConfig(BaseModel):
    tool: str
    credential_name: Optional[str] = None
    credential_id: Optional[str] = None
    credential_type: Optional[str] = None
    credential_personal: bool = False
    user_tool_id: Optional[str] = None
    mentioned: bool = False
    actions: list[ToolAction]
    source: Optional[Literal["custom", "platform"]] = None
    addresses: Optional[list[str]] = None


class LLMGenerationRequest(LegacyByokWarningModel):
    model_config = ConfigDict(extra="ignore")

    provider: str
    model: str
    input: Union[str, list[V2ChatMessage]]
    max_output_tokens: Optional[int] = Field(default=None, ge=0)
    stream: Optional[bool] = False
    is_json_output: Optional[bool] = False
    json_schema: Optional[Union[str, dict]] = None
    tool_config: Optional[list[ToolConfig]] = None
    is_chat_agent: Optional[bool] = False
    # LiteLLM / OpenAI-compatible extras
    stop: Optional[Union[str, list[str]]] = None
    seed: Optional[int] = None
    reasoning_effort: Optional[str] = None
    # File attachments (URL, local path, or base64 data URI). Images are sent as
    # image_url content blocks; other files as input_file content blocks.
    files: Optional[list[str]] = None
    # BYOK
    credential_name: Optional[str] = None
    # KB augmentation
    kb_names: Optional[list[str]] = None
    top_k: Optional[int] = Field(default=5, ge=1, le=100)
    is_chat_agent: Optional[bool] = False
    # Platform or tenant custom skill names whose instructions are injected into the input
    skill_names: Optional[list[str]] = None
    # Credit / reference metadata (mirrors legacy payload expectations)
    ref_type: str = ""
    ref_id: str = ""
    ref_name: str = ""
    action: str = ""
    # Conversation tracking
    conversation_id: Optional[str] = None
    flow_version_id: Optional[str] = None
    is_temp_chat: bool = False

    @field_validator("tool_config", mode="before")
    @classmethod
    def _ignore_legacy_object_tool_config(cls, value):
        # IMPORTANT NOTE: pre-tools flow runners sent an object-shaped config
        # that v2 ignored; keep those requests on the no-tools path.
        if isinstance(value, dict):
            return None
        return value

    @model_validator(mode="after")
    def _validate_json_output(self) -> "LLMGenerationRequest":
        # JSON output mode is valid on its own (provider JSON mode) even when no
        # schema is supplied. A schema implies JSON output, so enable it so the
        # request is processed with the provider's structured-output capability.
        if self.json_schema:
            self.is_json_output = True
        return self


class LLMGenerationResponse(BaseModel):
    provider: str
    model: str
    output: Union[str, dict, list, Any]
    tools: Optional[list[dict]] = Field(
        default=None, exclude_if=lambda value: value is None
    )
    status: Literal[
        "completed", "failed", "in_progress", "cancelled", "queued", "incomplete"
    ] = "completed"
    finish_reason: Optional[str] = None
    created_on: datetime = Field(default_factory=_utc_now)
    max_output_tokens: Optional[int] = None
    stream: bool = False
    time_taken: Optional[float] = 0.0
    input_tokens: Optional[int] = 0
    input_cached_tokens: Optional[int] = 0
    cache_write_tokens: Optional[int] = Field(
        default=0, exclude_if=lambda value: not value
    )
    output_tokens: Optional[int] = 0
    output_reasoning_tokens: Optional[int] = 0
    is_json_output: Optional[bool] = False
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')
    error: Optional[str] = None
    conversation_id: Optional[str] = None
    is_temp_chat: bool = False


class LLMGenerationChunk(BaseModel):
    provider: str
    model: str
    output: str
    conversation_id: Optional[str] = None
    # Indicates whether this is the final chunk of the stream.
    done: Optional[bool] = False
    # Human-readable error, set on the final chunk when streaming fails after
    # the response has started so the client is not silently truncated.
    error: Optional[str] = None


class PromptGenerationRequest(BaseModel):
    """Prompt-generation request from Studio; ``refType`` is required when ``promptTarget`` is Template."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    ref_type: str = Field(default="", alias="refType")
    prompt_target: str = Field(default="Template", alias="promptTarget")
    ref_id: str = Field(default="", alias="refId")
    ref_name: str = Field(alias="refName")
    payload: str = Field(alias="payload")


class PromptGenerationResponse(BaseModel):
    """ServiceResponse-shaped envelope so Studio's ``IHttpResponse<string>`` handling works unchanged."""

    data: str
    status_code: int = Field(default=200, serialization_alias="statusCode")
    message: str


class EmbeddingRequest(LegacyByokWarningModel):
    model_config = ConfigDict(extra="ignore")

    provider: str
    model: str
    input: Union[str, list[str]]
    dimensions: Optional[int] = None
    encoding_format: Literal["float", "base64"] = "float"
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')
    # Credit / reference metadata
    reference_id: Optional[str] = None
    reference_type: Optional[str] = None
    reference_name: Optional[str] = None
    action: str = ""


class EmbeddingResponse(BaseModel):
    provider: str
    model: str
    embeddings: list[list[float]]
    created_on: datetime = Field(default_factory=_utc_now)
    time_taken: Optional[float] = 0.0
    input_tokens: Optional[int] = 0
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')
    status: Literal["completed", "failed"] = "completed"
    error: Optional[str] = None


class ProviderInfo(BaseModel):
    """A provider as reported by LiteLLM (dynamic).

    `capabilities` is the set of capabilities (text/embedding/tts/stt, ...) the
    provider supports, derived from its models in LiteLLM's model catalog.
    Models are NOT included here; they are served separately by the
    `/v2/llm/models` endpoint.
    """
    name: str
    capabilities: list[str] = Field(default_factory=list)


class ProvidersResponse(BaseModel):
    providers: list[ProviderInfo]
    count: int = 0


class ModelInfo(BaseModel):
    """Per-model metadata resolved from LiteLLM's cost/model catalog.

    `capability` is the normalized capability ('text'/'embedding'/'tts'/'stt')
    derived from LiteLLM's raw `mode`. `metadata` carries the full raw
    `litellm.model_cost` entry so no provider info is lost.
    """
    id: str
    provider: Optional[str] = None
    capability: Optional[str] = None
    mode: Optional[str] = None
    max_input_tokens: Optional[int] = None
    max_output_tokens: Optional[int] = None
    max_tokens: Optional[int] = None
    input_cost_per_token: Optional[float] = None
    output_cost_per_token: Optional[float] = None
    cache_read_input_token_cost: Optional[float] = None
    supports_function_calling: Optional[bool] = None
    supports_parallel_function_calling: Optional[bool] = None
    supports_vision: Optional[bool] = None
    supports_system_messages: Optional[bool] = None
    supports_response_schema: Optional[bool] = None
    supports_prompt_caching: Optional[bool] = None
    supports_pdf_input: Optional[bool] = None
    metadata: dict = Field(default_factory=dict)


class ModelsResponse(BaseModel):
    provider: str
    models: list[ModelInfo]
    count: int = 0


class STTRequest(LegacyByokWarningModel):
    """Self-contained Speech-to-Text request for the LiteLLM feature.

    Mirrors the ElevenLabs `STTProviderRequest` contract (coexists with it) but
    is intentionally defined here so the LiteLLM feature never imports from the
    ElevenLabs `stt_providers` schemas.
    """
    model_config = ConfigDict(extra="ignore")

    provider: str
    model: str
    input: str  # URL, local path, or base64 data URI
    language: Optional[str] = None
    stream: bool = False
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')
    ref_type: str = ""
    ref_id: str = ""
    ref_name: str = ""
    action: str = ""


class STTResponse(BaseModel):
    provider: str
    model: str
    output: Optional[str] = None
    status: Literal["completed", "failed"] = "completed"
    error: Optional[str] = None
    stream: bool = False
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')
    duration_seconds: Optional[float] = None
    token_count: Optional[float] = None
    time_taken: Optional[float] = None
    created_on: datetime = Field(default_factory=_utc_now)
    ref_id: Optional[str] = None
    ref_type: Optional[str] = None
    ref_name: Optional[str] = None
    action: Optional[str] = None


class PronunciationEntry(BaseModel):
    """A term and the way it should be spoken by text-to-speech."""

    term: str
    pronunciation: str


class TTSRequest(LegacyByokWarningModel):
    """Self-contained Text-to-Speech request for the LiteLLM feature.

    Mirrors the ElevenLabs `TTSProviderRequest` contract (coexists with it) but
    is intentionally defined here so the LiteLLM feature never imports from the
    ElevenLabs `tts_providers` schemas.
    """
    model_config = ConfigDict(extra="ignore")

    provider: str
    model: str
    input: str
    voice_id: Optional[str] = None
    language: Optional[str] = None
    speed: float = 1.0
    stream: bool = False
    pronunciations: Optional[list[PronunciationEntry]] = None
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')
    ref_type: str = ""
    ref_id: str = ""
    ref_name: str = ""
    action: str = ""


class TTSResponse(BaseModel):
    provider: str
    model: str
    output: Optional[str] = None  # base64-encoded audio
    status: Literal["completed", "failed"] = "completed"
    error: Optional[str] = None
    stream: bool = False
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')
    token_count: Optional[float] = None
    time_taken: Optional[float] = None
    created_on: datetime = Field(default_factory=_utc_now)
    ref_id: Optional[str] = None
    ref_type: Optional[str] = None
    ref_name: Optional[str] = None
    action: Optional[str] = None


# Common web image types accepted as reference input. Enforced by the images
# route, the provider and the Studio picker so rejects share one message.
IMAGE_REFERENCE_MIME_TYPES = ("image/png", "image/jpeg", "image/webp")

# One shared cap enforced in Studio, the provider and the runner before any
# provider call: at most 4 references and 10 MB total per run.
IMAGE_REFERENCE_MAX_COUNT = 4
IMAGE_REFERENCE_MAX_TOTAL_BYTES = 10 * 1024 * 1024
IMAGE_REFERENCE_LIMIT_MESSAGE = (
    "You can attach up to 4 reference images with a combined size of 10 MB."
)

# Empty prompts are rejected in the Test tab and the runner with this message.
IMAGE_EMPTY_PROMPT_MESSAGE = "Enter a prompt first."

# Analyse on a pure image model is rejected before any provider call so the
# Test tab and the runner show one shared message instead of echoing an image.
IMAGE_TEXT_TASK_MESSAGE = (
    "This image model only creates or edits images and cannot describe or compare them. "
    "Use a conversational image model such as Gemini Flash Image, or ask Text AI."
)

# Generate and Analyse are explicit operations: Studio and the runner send the
# selected option, so these guards never depend on the prompt wording.
IMAGE_GENERATE_TEXT_MODEL_MESSAGE = (
    "This model answers text and cannot create or edit images. "
    "Switch Operation to Analyse."
)
IMAGE_TEXT_NO_VISION_MESSAGE = (
    "This model cannot read images. Choose a vision-capable model for Analyse."
)
IMAGE_GENERATE_EMPTY_MESSAGE = (
    "The model returned no image. Switch Operation to Analyse for a text answer."
)
IMAGE_ANALYSE_EMPTY_MESSAGE = (
    "The model returned no text. Switch Operation to Generate to create or edit an image."
)

# Generic size and quality sets with model-default fallbacks. Each model uses
# what it supports and falls back to its own default otherwise.
IMAGE_ALLOWED_SIZES = ("1024x1024", "1536x1024", "1024x1536", "auto")
IMAGE_ALLOWED_QUALITIES = ("low", "medium", "high")
IMAGE_REFERENCE_URL_MESSAGE = "Only https:// image URLs are accepted as references."
IMAGE_REFERENCE_CONTENT_MESSAGE = (
    "The reference image URL did not return a PNG, JPEG or WebP image."
)


class ImageRequest(LegacyByokWarningModel):
    """Self-contained image generate/edit/analyse request for the LiteLLM feature.

    ``operation`` decides the job: ``generate`` creates or edits an image and
    ``analyse`` answers about images in words. ``reference_images`` are optional
    base64 data URLs or ``https://`` image URLs fetched server-side (PNG, JPEG
    or WebP). Image models run on the caller's own workspace credentials only,
    so platform credits never apply.
    """
    model_config = ConfigDict(extra="ignore")

    provider: str
    model: str
    prompt: str
    operation: Literal["generate", "analyse"] = "generate"
    reference_images: list[str] = Field(default_factory=list)
    size: Optional[str] = None
    quality: Optional[str] = None
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')
    ref_type: str = ""
    ref_id: str = ""
    ref_name: str = ""
    action: str = ""


class ImageResponse(BaseModel):
    provider: str
    model: str
    output: Optional[str] = None  # data URL of the single result image
    mime_type: Optional[str] = None
    text: Optional[str] = None  # the model's text answer for an analyse operation
    status: Literal["completed", "failed"] = "completed"
    error: Optional[str] = None
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')
    size: Optional[str] = None
    quality: Optional[str] = None
    input_tokens: Optional[int] = 0
    output_tokens: Optional[int] = 0
    time_taken: Optional[float] = None
    created_on: datetime = Field(default_factory=_utc_now)
    ref_id: Optional[str] = None
    ref_type: Optional[str] = None
    ref_name: Optional[str] = None
    action: Optional[str] = None
