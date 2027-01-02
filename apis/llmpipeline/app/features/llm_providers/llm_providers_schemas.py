# Schemas for LLM Providers feature
from pydantic import BaseModel, ConfigDict, Field
from typing import Dict, Optional, Literal, TypeAlias, Any
from datetime import datetime, timezone
from typing import Union, List

from app.features.litellm.core.legacy_byok import LegacyByokWarningModel

# Centralized provider literal for all schemas
ProviderLiteral: TypeAlias = Literal['openai', 'ollama', 'deepinfra', 'googlegemini', 'openrouter', "anthropic", "xai"]

# LLM message structure for chat-based models
class LLMMessage(BaseModel):
    role: Literal['system', 'developer', 'user', 'assistant', 'model']
    content: str

class ToolAction(BaseModel):
    action: str    # Action that the tool is permitted to perform (e.g. "send_email")
    approval: Literal["auto", "human"]    # Determines whether execution is automatic or requires approval


class ToolConfig(BaseModel):
    tool: str    # Name of the tool or external service (e.g. "gmail")
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')    # Credential reference (unique name) used to access the tool
    credential_id: Optional[str] = Field(default=None, validation_alias='credential_id', serialization_alias='credential_id')    # Credential reference (unique id) used to access the tool
    credential_type: Optional[str] = None    # Vault credential type the tool accepts (Home chat connector)
    credential_personal: bool = False    # Credential belongs to the calling user alone (Home chat personal credential)
    user_tool_id: Optional[str] = None    # Home chat user catalog entry (ai_UserTools.Id)
    mentioned: bool = False    # Home chat: the user forced this tool with @ in the message
    actions: List[ToolAction]    # List of permitted actions for this tool
    source: Optional[Literal["custom", "platform"]] = None    # Entity the tool is resolved from; absent tries the custom store first, then enabled platform tools
    addresses: Optional[List[str]] = None    # Mailboxes or sites a built-in Microsoft 365 tool may act on


# Request schema to generate LLM response
class LLMRequest(LegacyByokWarningModel):
    model_config = ConfigDict(extra="ignore")

    provider: ProviderLiteral
    model: str
    input: Union[str, List[LLMMessage]]  # Accepts string or list of messages
    files: Optional[List[str]] = None  
    tool_config: Optional[List[ToolConfig]] = None # Optional list of tool/service configurations
    is_json_output: Optional[bool] = False # Try to extract JSON from response and sends no streaming response in one go even if streaming is true
    json_schema: Optional[Union[str, dict]] = None  # Can be JSON string or dict object
    max_output_tokens: Optional[int] = Field(default=None, ge=0) # None or 0 means no limit
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name') # Credential reference (unique name)
    reasoning_effort: Optional[str] = None  # OpenAI reasoning models (o1/o3/gpt-5); Claude Opus/Sonnet 4.6+, Haiku 5+, Fable, Mythos in Home chat, voice and Text AI tool runs; Gemini 2.5+/3+ thinking models in Home chat, voice and Text AI tool runs; Grok 4.3/4.5/4.6/4.7 in Home chat and voice; OpenRouter reasoning families in Home chat, voice and Text AI tool runs: low | medium | high
    web_search: Optional[bool] = False  # Home chat only, on the caller's own key: lets a supporting Anthropic, OpenAI, Gemini 3+, xAI Grok or OpenRouter model search the web for this message
    stream: Optional[bool] = False
    is_chat_agent: Optional[bool] = False   # Whether the request originates from a chat agent
    voice_source: Optional[str] = None  # Set by the voice worker only: "Studio" is a signed-in person's browser call
    keep_variables: bool = False  # Keep run_python variables between runs of this chat
    build_key: Optional[str] = Field(default=None, max_length=64)  # Home chat Create click: one per Blueprint
    build_blueprint: Optional[str] = Field(default=None, max_length=20_000)  # The clicked Blueprint, all the build sees
    is_voice_agent: Optional[bool] = False   # Whether the request originates from a voice agent
    first_speaker: Optional[str] = None   # Voice agent turn order: "human" or "ai"
    introduction_text: Optional[str] = None   # Voice agent introduction already delivered to the caller (context only)
    voice_system_prompt: Optional[str] = None   # Voice agent persona (goal/role/instructions) composed by the workspace API
    manager_agent: Optional[dict] = None   # Voice agent delegation contract: {"target": str, "context": dict}
    manager_chain: Optional[List[dict]] = None   # Resolved manager registry, in configuration order
    handover_targets: Optional[List[dict]] = None   # Handover candidates for the active agent: identity dicts
    handover_pending: Optional[dict] = None   # Outstanding handover request this turn answers
    agent_metadata: Optional[dict] = None   # Speaking agent identity for persisted rows: {id, name, versionId, role, depth}
    voice_turn_id: Optional[int] = None   # Voice-only monotonic turn id shared by persisted rows and turn events
    handover_metadata: Optional[dict] = None   # Live handover description for this turn: {requestId, from, to, reason}
    handover_row_metadata: Optional[dict] = None   # Handover divider persisted once on the manager's first assistant row
    defer_handover: Optional[bool] = False   # True when the live voice adapter runs the manager turn after this stream
    persist_user_message: Optional[bool] = True   # False when the turn's user message is already stored
    turn_instruction: Optional[str] = None   # Voice-only instruction for a synthetic kickoff turn that has no caller message
    pronunciations: Optional[List[dict]] = None  # Voice agent term/pronunciation alias list passed to the TTS layer
    sfx: Optional[dict] = None  # Voice agent sound-effect passthrough: {"enabled": bool, "tool_call_cue_url": str, "ambience_url": str}
    generate_followup_messages: Optional[bool] = False  # Indicates whether follow-up messages should be generated for requests originating from a dynamic action or workflow.
    ref_type: str = "" # Type of the reference (e.g., "Agent", "Workflow")
    ref_id: str = "" # Identifier to link back to Agent/Workflow
    ref_name: str = "" # Name of the reference (e.g., name of the Agent/Workflow)
    action: str = "" # Action being performed (e.g., "AgentExecution", "WorkflowExecution")
    kb_names: Optional[List[str]] = None  # Knowledge base names used to scope KB chunk retrieval
    top_k: Optional[int] = Field(default=5, ge=1, le=100)  # Number of top chunks to retrieve from the knowledge base
    source_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)  # Minimum similarity score for KB chunks; None uses the default (0.1)
    skill_names: Optional[list[str]] = None # List of skills available to the agent for handling this request.
    available_skill_names: Optional[list[str]] = None # Landing chat only: skills the member may pick, exactly Home `/` offers; caps intent matching.
    conversation_id: Optional[str] = None   # Unique identifier for the conversation thread used to preserve context across requests.
    flow_version_id: Optional[str] = None   # Workspace flow version identity for persisted conversations.
    channel: Literal['chat', 'voice'] = 'chat'  # Conversation channel for persisted rows.
    is_temp_chat: bool = False  # If True, the conversation is kept in memory only and is not persisted.
    keep_user_turns: Optional[int] = Field(default=None, ge=0)  # Regenerate/edit: drop persisted turns after this many user turns before running
    max_short_term_turns: Optional[int] = Field(default=None, ge=0)  # Number of most recent conversation turns sent to the model; None or 0 means no limit
    redaction: Optional[dict] = None  # Voice agent PII policy applied before messages, transcripts, and webhook payloads are persisted or delivered

# Chat agent response schema
class ChatAgentResponse(BaseModel):
    text: str    # Message to display
    tools: Optional[List[dict]] = []    # Tool actions
    followup_messages: Optional[List[str]] = []  # Suggested actions the user can take next.
    recommended_actions: Optional[List[str]] = []  # Additional suggested next actions.

# Chunk response schema for streaming LLM response
class LLMChunkResponse(BaseModel):
    provider: ProviderLiteral
    model: str
    output: Union[str, dict, list, ChatAgentResponse]  # Text, JSON, or structured chat-agent response
    conversation_id: Optional[str] = None # Unique identifier for the conversation/thread. Use this to maintain conversation context across multiple requests.
    type: Optional[str] = None
    metadata: Optional[dict] = None  # Voice agent client hints (pronunciations, sfx) echoed to the caller
    
# Response schema for LLM full response or last chunk in streaming
class LLMResponse(BaseModel):
    provider: ProviderLiteral
    model: str
    output: Union[str, dict, list, ChatAgentResponse]  # Text, JSON, or structured chat-agent response
    tools: Optional[List[dict]] = Field(
        default=None, exclude_if=lambda value: value is None
    )  # Tool calls executed by the model and their results
    status: Optional[Literal['completed', 'failed', 'in_progress', 'cancelled', 'queued', 'incomplete']] = None
    finish_reason: Optional[str] = None
    created_on: datetime = datetime.now(timezone.utc)
    max_output_tokens: Optional[int] = None
    stream: bool = False
    time_taken: Optional[float] = 0.0
    input_tokens: Optional[int] = 0
    input_cached_tokens: Optional[int] = 0
    cache_write_tokens: Optional[int] = 0  # Cache-creation tokens, billed separately by some providers
    output_tokens: Optional[int] = 0
    output_reasoning_tokens: Optional[int] = 0
    is_json_output: Optional[bool] = False
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name') # Credential name
    error: Optional[str] = None
    skill_names: Optional[list[str]] = None # List of skills available to the agent for handling this request.
    conversation_id: Optional[str] = None   # Unique identifier for the conversation thread used to preserve context across requests.
    is_temp_chat: bool = False  # If True, the conversation is kept in memory only and is not persisted.


class EmbeddingRequest(LegacyByokWarningModel):
    model_config = ConfigDict(extra="ignore")

    provider: ProviderLiteral  # Embedding provider (e.g., openai, azure, etc.)
    model: str  # Model name used for generating embeddings
    input: Union[str, List[str]]  # Text or list of texts to embed
    dimensions: Optional[int] = None  # Output vector size (if supported)
    encoding_format: Literal['float', 'base64'] = 'float'  # Output format of embeddings
    reference_id: Optional[str] = None  # ID of related object (doc, record, etc.)
    reference_type: Optional[str] = None  # Type of reference (e.g., "document")
    reference_name: Optional[str] = None  # Human-readable name
    action: str # Action being performed (e.g., "AgentExecution", "WorkflowExecution")
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')  # Credential name

class EmbeddingResponse(BaseModel):
    provider: ProviderLiteral  # Provider used for embedding
    model: str  # Model used
    embeddings: List[List[float]]  # List of embedding vectors (one per input)
    created_on: datetime = datetime.now(timezone.utc)  # Timestamp of response creation
    time_taken: Optional[float] = 0.0  # Time taken to generate embeddings (in seconds)
    credential_name: Optional[str] = Field(default=None, validation_alias='credential_name', serialization_alias='credential_name')  # Credential name
    input_tokens: Optional[int] = 0  # Number of tokens processed
    status: Literal['completed', 'failed'] = 'completed'  # Execution status
    error: Optional[str] = None  # Error message if failed


class ToolParameter(BaseModel):
    type: str
    description: Optional[str] = None
    enum: Optional[List[str]] = None


class ToolDefinition(BaseModel):
    name: str
    description: str
    parameters: Dict[str, Any]


class ProviderTool(BaseModel):
    type: Literal["function"] = "function"
    function: ToolDefinition
