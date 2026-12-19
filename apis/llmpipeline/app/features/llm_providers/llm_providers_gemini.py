import json
import time
from app.features.auth.authenticated_user import User
import httpx
from datetime import datetime, timezone
from fastapi import HTTPException
from app.core.config import settings
from app.core.logger import log_exception, logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.core.credit_manager import CreditManagerService
from app.core.byok_usage_manager import ByokUsageManager
from app.features.litellm.core.credit_utils import agent_has_fixed_credits
from app.features.litellm.core.credentials import is_byok, resolve_credential_name
from app.features.llm_providers.llm_providers_schemas import (
    EmbeddingRequest,
    EmbeddingResponse,
    LLMChunkResponse,
    LLMRequest,
    LLMResponse,
)
from app.features.llm_providers.llm_providers_utils import extract_json_from_llm_response, extract_error_message, _file_input_filename
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from .llm_providers_base import BaseLLMProvider
from app.utils.file_converter_utils import file_to_base64

class GeminiProvider(BaseLLMProvider):
    """
    Gemini LLM provider implementation.
    Supports streaming, non-streaming, BYOK, and credit enforcement.
    """

    # Initialize Gemini provider with API URL and API key
    def __init__(
        self,
        api_url: str = settings.GEMINI_API_URL,
        api_key: str = settings.GEMINI_API_KEY,
    ):
        # Normalize Gemini API base URL
        self.api_url = api_url.rstrip("/")

        # Store Gemini API key for authentication
        self.api_key = api_key

    # Handle non-streaming Gemini LLM requests
    async def generate_llm_response(self, llm_request: LLMRequest, user: User):
        logger.info(f"[NO STREAMING] Prompt sent to Gemini with model: {llm_request.model}")

        # Validate BYOK credentials or check platform credits
        self._handle_byok_and_credits(llm_request, user)

        # Initialize container for raw Gemini response
        response_data = {}

        # Initialize default response object
        default_response = self._create_initial_llm_response_with_defaults(llm_request)

        # Capture request start time
        start_time = time.perf_counter()

        # Build Gemini request payload and headers
        payload, headers = self._create_request_payload_and_headers(llm_request)

        # Define timeout for long-running requests
        timeout = httpx.Timeout(600.0)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                # Send request to Gemini generateContent endpoint
                response = await client.post(
                    f"{self.api_url}/models/{llm_request.model}:generateContent",
                    headers=headers,
                    json=payload,
                )

                # Raise exception if HTTP response is not successful
                response.raise_for_status()

                # Parse Gemini API response
                response_data = response.json()
                
                # Log response data for debugging (pretty-printed for readability)
                logger.info(f"Gemini response data:\n{json.dumps(response_data, indent=2)}")
        
                # Extract generated text from response structure
                text_output = (
                    response_data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                
                # Convert output to JSON if requested
                if llm_request.is_json_output:
                    output = extract_json_from_llm_response(text_output)
                else:
                    output = text_output

                # Return standardized LLM response
                return self._create_final_llm_response(llm_request, default_response, start_time, output, user.access_token, response_data, user.space_id)

        except Exception as e:
            error_context = ""
            if "response_data" in locals() and isinstance(response_data, dict):
                error_context = response_data.get("error", "")

            # Surface the HTTP error response body when available (e.g. a 400
            # from Gemini includes a structured error detail that otherwise
            # gets swallowed because raise_for_status() throws before response.json()).
            http_body = ""
            resp = getattr(e, "response", None)
            if resp is not None:
                try:
                    http_body = resp.text
                except Exception:
                    http_body = ""

            log_exception(
                logger,
                e,
                f"GoogleGemini llm transactional request error: {http_body} ",
                error_context,
            )

            default_response.status = "failed"
            default_response.finish_reason = "error"
            default_response.error = extract_error_message(e)
            default_response.created_on = datetime.now(timezone.utc)
            default_response.time_taken = round(time.perf_counter() - start_time, 2)

            return default_response

    # Handle streaming Gemini LLM requests
    async def stream_llm_response(
        self, llm_request: LLMRequest, job_id: str, user: User
    ):
        logger.info(f"[STREAMING] Prompt sent to Gemini with model: {llm_request.model}")

        # Validate BYOK credentials or available credits
        self._handle_byok_and_credits(llm_request, user)

        # Initialize streaming chunk response object
        chunk_response = LLMChunkResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output="",
        )

        # Initialize buffer for JSON output aggregation
        buffer_output = ""

        # Initialize default response metadata
        default_response = self._create_initial_llm_response_with_defaults(llm_request)

        # Capture streaming start time
        start_time = time.perf_counter()

        # Build Gemini streaming payload and headers
        payload, headers = self._create_request_payload_and_headers(llm_request)

        # Define timeout for streaming request
        timeout = httpx.Timeout(600.0)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                # Open streaming connection to Gemini
                async with client.stream(
                    "POST",
                    f"{self.api_url}/models/{llm_request.model}:streamGenerateContent?alt=sse",
                    headers=headers,
                    json=payload,
                ) as response:
                    # Validate streaming response
                    response.raise_for_status()

                    usage_metadata = {}
                    finish_reason = None

                    async for line in response.aiter_lines():
                        # Stop streaming if job has been cancelled
                        if job_id not in active_llm_jobs:
                            logger.info(f"Job {job_id} cancelled. Stopping Gemini stream.")
                            break

                        # Skip empty streaming lines
                        if not line:
                            continue

                        clean_line = line.strip()

                        if clean_line.startswith("data:"):
                            clean_line = clean_line.replace("data:", "").strip()

                        if not clean_line or clean_line in ["[DONE]", ","]:
                            continue

                        try:
                            chunk = json.loads(clean_line)
                        except json.JSONDecodeError:
                            continue

                        # capture metadata
                        if "usageMetadata" in chunk:
                            usage_metadata = chunk["usageMetadata"]

                        candidates = chunk.get("candidates", [])
                        if not candidates:
                            continue

                        finish_reason = candidates[0].get("finishReason")

                        parts = candidates[0].get("content", {}).get("parts", [])

                        for part in parts:
                            delta = part.get("text")

                            if not delta:
                                continue

                            buffer_output += delta

                            # stream like OpenAI
                            chunk_response.output = delta
                            yield chunk_response.model_dump_json() + "\n"


                    # FINAL RESPONSE
                    if llm_request.is_json_output:
                        try:
                            final_output = extract_json_from_llm_response(buffer_output)
                        except Exception:
                            final_output = buffer_output
                    else:
                        final_output = buffer_output

                    final_response_data = {
                        "usageMetadata": usage_metadata,
                        "candidates": [{"finishReason": finish_reason}]
                    }

                    final_response = self._create_final_llm_response(
                        llm_request,
                        default_response,
                        start_time,
                        final_output,
                        user.access_token,
                        final_response_data,
                        user.space_id,
                    )

                    yield final_response.model_dump_json() + "\n"

        except HTTPException:
            raise
        except Exception as e:
            # Log streaming failure
            log_exception(logger, e, "Gemini streaming failed")

            default_response.status = "failed"
            default_response.finish_reason = "error"
            default_response.error = extract_error_message(e)
            default_response.created_on = datetime.now(timezone.utc)
            default_response.time_taken = round(time.perf_counter() - start_time, 2)

            yield default_response.model_dump_json() + "\n"

    # Helper: Build Gemini request payload and authentication headers
    def _create_request_payload_and_headers(self, llm_request: LLMRequest):
        # Initialize contents list
        contents = []
        system_parts = []
        
         # Process input: string or list of messages
        if isinstance(llm_request.input, str):
            # If input is a string, treat it as a "text" message
            contents.append({
                "role": "user",
                "parts": [{"text": llm_request.input}]
            })
        elif isinstance(llm_request.input, list):
            for msg in llm_request.input:
                if not (hasattr(msg, "role") and hasattr(msg, "content")):
                    continue

                role = msg.role.lower()

                if role == "system":
                    # Collect all system instructions
                    system_parts.append({"text": msg.content})
                else:
                    # Gemini supports only "user" and "model" roles
                    gemini_role = "model" if role in {"assistant", "model"} else "user"
                    contents.append({
                        "role": gemini_role,
                        "parts": [{"text": msg.content}]
                    })
        else:
            raise ValueError("Input must be a string or a list of messages.")

        # Add files if any are provided (Gemini 'inline_data')
        if llm_request.files:
            for file_data in llm_request.files:
                base64_uri = file_to_base64(file_data)
                if not base64_uri:
                    continue  # skip invalid files

                # Extract MIME type and encoded content from the data URI
                if base64_uri.startswith("data:"):
                    mime_type = base64_uri.split(";")[0].replace("data:", "")
                    encoded_content = base64_uri.split(",")[1]
                else:
                    mime_type = "application/octet-stream"
                    encoded_content = base64_uri

                # Gemini expects a role on every content entry. Re-use the last user
                # entry's role if available, otherwise create a user entry.
                target_role = "user"
                if contents and contents[-1].get("role") in ("user", "model"):
                    target_role = contents[-1].get("role")

                contents.append({
                    "role": target_role,
                    "parts": [
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": encoded_content
                            }
                        }
                    ]
                })

        generation_config = {
            "responseMimeType": "text/plain"  # Default MIME type; may be overridden below
        }
        # If max_output_tokens is provided and greater than 0 (in python 0 is falsy), include it in the payload
        if llm_request.max_output_tokens:
             generation_config["maxOutputTokens"] = llm_request.max_output_tokens
        
        # If JSON schema is defined, include it and set MIME type to application/json
        if llm_request.json_schema:
            schema = llm_request.json_schema
            if isinstance(schema, str):
                try:
                    schema = json.loads(schema)
                except json.JSONDecodeError:
                    # Keep original value; Gemini will validate and return explicit error details.
                    pass
            generation_config["responseSchema"] = schema
            generation_config["responseMimeType"] = "application/json"

        # If JSON output is requested (and no schema), set MIME type to application/json
        elif llm_request.is_json_output:
            generation_config["responseMimeType"] = "application/json"
            
        # Create the final payload
        payload = {
            "contents": contents,
            "generationConfig": generation_config,
        }

        # Construct request headers for Gemini API
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json"
        }

        return payload, headers
    
    # Helper: Handle BYOK credentials or enforce platform credit usage
    def _handle_byok_and_credits(self, llm_request: LLMRequest, user: User):
        if is_byok(llm_request.credential_name):
            vault_credential = VaultCredentialManager()

            # Retrieve API credentials from the secure vault credential (scoped by tenant/space)
            credential = vault_credential.get_vault_credential_secret_by_name(
                llm_request.credential_name,
                user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
                provider=llm_request.provider,
                model=llm_request.model,
                capability="text",
            )

            # Reject request if credentials are invalid
            if not credential:
                raise HTTPException(400, "Invalid BYOK credentials")

            # Override Host and API key (support both wrapped and flat data shapes)
            credential_data = credential.get("data") or credential
            self.api_url = credential_data.get("Host") or credential_data.get("Url")
            self.api_key = credential_data.get("ApiKey")

            # Guard against malformed credentials so .rstrip() doesn't crash on None
            if not self.api_url or not self.api_key:
                raise HTTPException(400, "Invalid BYOK credentials")

        else:
            # Enforce credit availability for platform-managed usage
            credit_mgr = CreditManagerService()

            # Reject request if credits are insufficient
            if not credit_mgr.has_sufficient_credits("gemini", user.access_token):
                raise HTTPException(400, "Insufficient credits")

    # Helper: Create llm_response object with default values
    def _create_initial_llm_response_with_defaults(self, llm_request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output="",
            status=None,
            finish_reason=None,
            stream=llm_request.stream,
            max_output_tokens=llm_request.max_output_tokens,
            is_json_output=llm_request.is_json_output,
            credential_name=llm_request.credential_name,
            error=None
        )

    # Helper: Create final LLM response with metadata, token usage, and credit posting
    def _create_final_llm_response(self, llm_request: LLMRequest, default_llm_response_obj: LLMResponse, start_time: float, output: str, jwt: str, response_data, space_id: str = None) -> LLMResponse:
        # Create a copy of the default llm_response_obj
        llm_response = default_llm_response_obj
        
        # End Time. To get total time taken for LLM response
        end_time = time.perf_counter()
        
        # Extract token usage metadata from the Gemini response
        usage_metadata = response_data.get("usageMetadata", {})
        
        # List of model output candidates returned by Gemini
        candidates = response_data.get("candidates", [{}])[0]
        
        # Final text output produced by the LLM
        llm_response.output = output
        
        # Overall status of the LLM request (e.g., success, error, completed)
        llm_response.status = self._map_gemini_finish_reason_to_status(candidates.get("finishReason", ""))

        # Reason the model stopped generating output (e.g., STOP, MAX_TOKENS, SAFETY)
        llm_response.finish_reason = self._map_gemini_finish_reason_to_finish_reason(candidates.get("finishReason", ""))

        # Timestamp when the response object is created
        llm_response.created_on = datetime.now(timezone.utc)
        
        # Total time taken for the LLM call (in seconds)
        llm_response.time_taken = round(end_time - start_time, 2)
                
        # Extract the prompt token count
        llm_response.input_tokens = usage_metadata.get("promptTokenCount", 0)
        
        # Extract the completion token count
        llm_response.output_tokens = usage_metadata.get("candidatesTokenCount", 0)
        
        # Extract cached tokens (Gemini returns these when using Context Caching)
        # This represents tokens retrieved from the cache (not billed as fresh input)
        llm_response.input_cached_tokens = usage_metadata.get("cachedContentTokenCount", 0)
        
        # Extract reasoning tokens (available in Gemini 3 thinking models)
        # These are internal "thought" tokens generated before the final answer
        llm_response.output_reasoning_tokens = usage_metadata.get("thoughtTokenCount", 0)
        
        if not is_byok(llm_request.credential_name):
            # Skip token-based deduction when the agent has a fixed-credits override.
            if agent_has_fixed_credits(llm_request.ref_id, jwt):
                logger.info(f"Skipping platform credit usage for agent {llm_request.ref_id} (fixed credits).")
                return llm_response

            # Prepare the credit usage data
            credit_usage_data = self._build_gemini_credit_usage(llm_request, llm_response, space_id)

            # Initialize the CreditManagerService
            credit_manager = CreditManagerService()

            # Post the credit usage data
            try:
                credit_manager.post_credit_usage(task="gemini", request=credit_usage_data, jwt=jwt)
                logger.info(f"Successfully posted credit usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post credit usage data for request ID {llm_request.ref_id}. Error: {str(e)}")
                raise HTTPException(status_code=500, detail=f"Failed to post credit usage: {str(e)}")

        else:
            try:
                byok_usage_data = self._build_gemini_byok_usage(llm_request, llm_response, space_id, jwt)

                # Initialize the ByokUsageManager
                byok_manager = ByokUsageManager()

                # Post the BYOK usage data
                byok_manager.post_byok_usage(task="gemini", request=byok_usage_data, jwt=jwt)
                logger.info(f"Successfully posted BYOK usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post BYOK usage data for request ID {llm_request.ref_id}. Error: {str(e)}")

        # Return the final llm_response
        return llm_response
    
    # Helper: Map Gemini finish_reason to LLMResponse status
    def _map_gemini_finish_reason_to_status(self, finish_reason: str) -> str:
        # Define mapping for Gemini finish reasons
        mapping = {
            "STOP": "completed",
            "MAX_TOKENS": "incomplete",
            "SAFETY": "content_filter",  
            "RECITATION": "content_filter",  
            "LANGUAGE": "content_filter",  
            "BLOCKLIST": "content_filter",  
            "PROHIBITED_CONTENT": "content_filter",  
            "SPII": "content_filter",  
            "IMAGE_SAFETY": "content_filter",  
            "IMAGE_PROHIBITED_CONTENT": "content_filter",  
            "IMAGE_RECITATION": "content_filter",
            "UNEXPECTED_TOOL_CALL": "failed",  
            "TOO_MANY_TOOL_CALLS": "failed",  
            "MISSING_THOUGHT_SIGNATURE": "failed", 
            "IMAGE_OTHER": "failed",  
            "NO_IMAGE": "failed",  
            "OTHER": "failed",  
            "MALFORMED_FUNCTION_CALL": "failed",  
            "tool_calls": "tool_calls",
            "cancelled": "cancelled"
        }
        
        # First try to get mapped status
        mapped_status = mapping.get(finish_reason)
        
        # Return mapped status if found
        if mapped_status:
            return mapped_status

        # Log the raw finish_reason if not mapped
        logger.debug(f"Raw Gemini finish_reason: {finish_reason}")
        return "unknown"

    # Helper: Map Gemini finish_reason to OpenAI-compatible finish_reason
    def _map_gemini_finish_reason_to_finish_reason(self, finish_reason: str) -> str:
        # Define mapping for Gemini finish reasons to OpenAI-compatible finish reasons
        mapping = {
            "MAX_TOKENS": "max_output_tokens",  
            "STOP": "stop",  
            "SAFETY": "content_filter",  
            "RECITATION": "content_filter",  
            "LANGUAGE": "content_filter",  
            "OTHER": "error",  
            "BLOCKLIST": "content_filter",  
            "PROHIBITED_CONTENT": "content_filter",  
            "SPII": "content_filter",  
            "MALFORMED_FUNCTION_CALL": "error",  
            "IMAGE_SAFETY": "content_filter",  
            "IMAGE_PROHIBITED_CONTENT": "content_filter",  
            "IMAGE_OTHER": "error",  
            "NO_IMAGE": "error",  
            "IMAGE_RECITATION": "content_filter",  
            "UNEXPECTED_TOOL_CALL": "error",  
            "TOO_MANY_TOOL_CALLS": "error",  
            "MISSING_THOUGHT_SIGNATURE": "error",  
        }
        
        # Return the mapped finish_reason, or None if not found
        return mapping.get(finish_reason, None)
    
    # Helper: Build Gemini credit usage
    def _build_gemini_credit_usage(self, llm_request: LLMRequest, llm_response: LLMResponse, space_id: str = None):
        """
        Build credit usage specifically for Gemini models.

        - Maps model → CreditServicesEnum
        - Handles missing/invalid token values safely
        - Supports future models via fallback
        """

        # Normalize model name
        model_name = (llm_request.model or "").strip().lower()

        # Safe token extraction
        input_tokens = max(getattr(llm_response, "input_tokens", 0) or 0, 0)
        output_tokens = max(getattr(llm_response, "output_tokens", 0) or 0, 0)
        cached_tokens = max(getattr(llm_response, "input_cached_tokens", 0) or 0, 0)

        # Gemini Model → Enum Mapping
        GEMINI_MODEL_MAP = {
            "gemini-2.5-flash": {
                "input": "Gemini25FlashInput",
                "output": "Gemini25FlashOutput",
                "cache": "Gemini25FlashCached",
            },
            "gemini-2.5-flash-lite": {
                "input": "Gemini25FlashLiteInput",
                "output": "Gemini25FlashLiteOutput",
                "cache": "Gemini25FlashLiteCached",
            },
            "gemini-3.1-flash-lite": {
                "input": "Gemini31FlashLiteInput",
                "output": "Gemini31FlashLiteOutput",
                "cache": "Gemini31FlashLiteCached",
            },
        }

        # Resolve service mapping
        service_map = GEMINI_MODEL_MAP.get(model_name)

        if not service_map:
            for key, value in GEMINI_MODEL_MAP.items():
                if model_name.startswith(key):
                    service_map = value
                    break

        # Fallback (future-proof)
        if not service_map:
            normalized = "".join(part.capitalize() for part in model_name.split("-"))
            service_map = {
                "input": f"{normalized}Input",
                "output": f"{normalized}Output",
                "cache": f"{normalized}Cached",
            }

        # Helper to build entry
        def build_entry(service_type, tokens):
            return {
                "ServiceType": service_type,
                "ConsumedUnit": tokens,
                "RefType": llm_request.ref_type,
                "RefId": llm_request.ref_id,
                "RefName": llm_request.ref_name,
                "Action": llm_request.action,
                "TriggeredByAgent": llm_request.ref_name,
                "SpaceId": space_id,
            }

        credit_usage = []

        # Add token usage entries
        if input_tokens > 0:
            credit_usage.append(build_entry(service_map["input"], input_tokens))

        if cached_tokens > 0:
            credit_usage.append(build_entry(service_map["cache"], cached_tokens))

        if output_tokens > 0:
            credit_usage.append(build_entry(service_map["output"], output_tokens))

        return credit_usage

    # Helper: Build Gemini BYOK usage
    def _build_gemini_byok_usage(self, llm_request: LLMRequest, llm_response: LLMResponse, space_id: str = None, jwt: str = None):
        """
        Build BYOK usage specifically for Gemini models.

        - Maps model → CreditServicesEnum
        - Handles missing/invalid token values safely
        - Carries the vault credential attribution
        """

        # Normalize model name
        model_name = (llm_request.model or "").strip().lower()

        # Safe token extraction
        input_tokens = max(getattr(llm_response, "input_tokens", 0) or 0, 0)
        output_tokens = max(getattr(llm_response, "output_tokens", 0) or 0, 0)
        cached_tokens = max(getattr(llm_response, "input_cached_tokens", 0) or 0, 0)

        # Gemini Model → Enum Mapping
        GEMINI_MODEL_MAP = {
            "gemini-2.5-flash": {
                "input": "Gemini25FlashInput",
                "output": "Gemini25FlashOutput",
                "cache": "Gemini25FlashCached",
            },
            "gemini-2.5-flash-lite": {
                "input": "Gemini25FlashLiteInput",
                "output": "Gemini25FlashLiteOutput",
                "cache": "Gemini25FlashLiteCached",
            },
            "gemini-3.1-flash-lite": {
                "input": "Gemini31FlashLiteInput",
                "output": "Gemini31FlashLiteOutput",
                "cache": "Gemini31FlashLiteCached",
            },
        }

        # Resolve service mapping
        service_map = GEMINI_MODEL_MAP.get(model_name)

        if not service_map:
            for key, value in GEMINI_MODEL_MAP.items():
                if model_name.startswith(key):
                    service_map = value
                    break

        # Fallback (future-proof)
        if not service_map:
            normalized = "".join(part.capitalize() for part in model_name.split("-"))
            service_map = {
                "input": f"{normalized}Input",
                "output": f"{normalized}Output",
                "cache": f"{normalized}Cached",
            }

        # Resolve the vault credential name for attribution
        credential_name = resolve_credential_name(
            llm_request.credential_name,
            jwt=jwt,
            provider=llm_request.provider,
            model=llm_request.model,
            capability="text",
        )

        # Helper to build entry
        def build_entry(service_type, tokens):
            return {
                "ServiceType": service_type,
                "Provider": llm_request.provider,
                "Model": llm_request.model,
                "ConsumedUnit": tokens,
                "UnitType": "Tokens",
                "CredentialName": credential_name,
                "RefType": llm_request.ref_type,
                "RefId": llm_request.ref_id,
                "RefName": llm_request.ref_name,
                "Action": llm_request.action,
                "TriggeredByAgent": llm_request.ref_name,
                "SpaceId": space_id,
            }

        byok_usage = []

        # Add token usage entries
        if input_tokens > 0:
            byok_usage.append(build_entry(service_map["input"], input_tokens))

        if cached_tokens > 0:
            byok_usage.append(build_entry(service_map["cache"], cached_tokens))

        if output_tokens > 0:
            byok_usage.append(build_entry(service_map["output"], output_tokens))

        return byok_usage
   
   # Method: Generate embeddings using Gemini
    async def generate_embeddings(self, embedding_request: EmbeddingRequest, user: User):
        logger.info(f"[EMBEDDING] Request sent to Gemini with model: {embedding_request.model}")

        # Handle BYOK or credits
        if is_byok(embedding_request.credential_name):
            vault_credential = VaultCredentialManager()
            credential = vault_credential.get_vault_credential_secret_by_name(
                embedding_request.credential_name,
                user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
                provider=embedding_request.provider,
                model=embedding_request.model,
                capability="embedding",
            )

            if not credential:
                raise HTTPException(400, "Invalid BYOK credentials")

            credential_data = credential.get("data") or credential
            self.api_url = credential_data.get("Host") or credential_data.get("Url")
            self.api_key = credential_data.get("ApiKey")

            if not self.api_url or not self.api_key:
                raise HTTPException(400, "Invalid BYOK credentials")

            self.api_url = self.api_url.rstrip("/")

        else:
            credit_mgr = CreditManagerService()
            if not credit_mgr.has_sufficient_credits("gemini", user.access_token):
                raise HTTPException(400, "Insufficient credits")
            
        response_data = {}
        start_time = time.perf_counter()
        input_texts = (
            embedding_request.input
            if isinstance(embedding_request.input, list)
            else [embedding_request.input]
        )

        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json"
        }

        timeout = httpx.Timeout(300.0)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                # Gemini embedContent returns a single embedding. For multiple chunks,
                # use batchEmbedContents to receive one embedding per input text.
                if len(input_texts) > 1:
                    payload = {
                        "requests": [
                            {
                                "model": f"models/{embedding_request.model}",
                                "content": {
                                    "parts": [{"text": text}],
                                },
                            }
                            for text in input_texts
                        ]
                    }
                    response = await client.post(
                        f"{self.api_url}/models/{embedding_request.model}:batchEmbedContents",
                        headers=headers,
                        json=payload,
                    )
                else:
                    payload = {
                        "model": f"models/{embedding_request.model}",
                        "content": {
                            "parts": [{"text": input_texts[0]}],
                        },
                    }
                    response = await client.post(
                        f"{self.api_url}/models/{embedding_request.model}:embedContent",
                        headers=headers,
                        json=payload,
                    )

                response.raise_for_status()
                response_data = response.json()

                # Extract embeddings (Gemini structure)
                embeddings = []

                if "embedding" in response_data:
                    embeddings.append(response_data["embedding"]["values"])

                elif "embeddings" in response_data:
                    embeddings = [item["values"] for item in response_data["embeddings"]]

                end_time = time.perf_counter()

                embedding_response = EmbeddingResponse(
                    provider = embedding_request.provider,
                    model = embedding_request.model,
                    embeddings = embeddings,
                    created_on = datetime.now(timezone.utc),
                    time_taken = round(end_time - start_time, 2),
                    input_tokens = response_data.get("usageMetadata", {}).get("promptTokenCount", 0),
                    credential_id = embedding_request.credential_name,
                    status = "completed"
                )

                # Credit usage
                if not is_byok(embedding_request.credential_name):
                    credit_usage = self._build_gemini_embedding_credit_usage(
                        embedding_request,
                        embedding_response,
                        user.space_id
                    )

                    credit_manager = CreditManagerService()
                    try:
                        credit_manager.post_credit_usage(
                            task="gemini",
                            request=credit_usage,
                            jwt=user.access_token
                        )
                        logger.info("Gemini embedding credit usage posted successfully.")
                    except Exception as e:
                        logger.error(f"Failed to post embedding credit usage: {str(e)}")
                        raise HTTPException(status_code=500, detail="Credit usage failed")

                else:
                    byok_usage = self._build_gemini_embedding_byok_usage(
                        embedding_request,
                        embedding_response,
                        user.space_id,
                        user.access_token
                    )

                    byok_manager = ByokUsageManager()
                    try:
                        if byok_usage:
                            byok_manager.post_byok_usage(
                                task="gemini",
                                request=byok_usage,
                                jwt=user.access_token
                            )
                        logger.info("Gemini embedding BYOK usage posted successfully.")
                    except Exception as e:
                        logger.error(f"Failed to post embedding BYOK usage: {str(e)}")

                return embedding_response

        except Exception as e:
            log_exception(logger, e, "Gemini embedding error", response_data.get("error", ""))

            return EmbeddingResponse(
                provider=embedding_request.provider,
                model=embedding_request.model,
                embeddings=[],
                status="failed",
                error=str(e)
            )
    
    def _build_gemini_embedding_credit_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
    ):
        """
        Construct credit usage payload for Gemini embedding requests.

        - Resolves the model name to an internal ServiceType
        - Uses input token count as the consumed unit
        """

        # Normalize model name (handles None, casing, and extra spaces)
        model_name = (embedding_request.model or "").strip().lower()

        # Ensure token usage is always non-negative
        input_tokens = max(embedding_response.input_tokens or 0, 0)

        # Mapping of Gemini embedding models to internal service identifiers
        GEMINI_EMBEDDING_MODEL_MAP = {
            "gemini-embedding-001": "GeminiEmbeddingV1",
            "gemini-embedding-2-preview": "GeminiEmbeddingV2Preview",
        }

        # Resolve service type based on model name
        service_type = GEMINI_EMBEDDING_MODEL_MAP.get(model_name)

        # Build and return usage payload
        return [{
            "ServiceType": service_type,
            "ConsumedUnit": input_tokens,
            "RefType": embedding_request.reference_type,
            "RefId": embedding_request.reference_id,
            "RefName": embedding_request.reference_name,
            "Action": embedding_request.action,
            "TriggeredByAgent": None,
            "SpaceId": space_id,
        }]

    def _build_gemini_embedding_byok_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
        jwt: str = None,
    ):
        """
        Construct BYOK usage payload for Gemini embedding requests.

        - Resolves the model name to an internal ServiceType
        - Uses input token count as the consumed unit
        - Carries the vault credential attribution
        """

        # Normalize model name (handles None, casing, and extra spaces)
        model_name = (embedding_request.model or "").strip().lower()

        # Ensure token usage is always non-negative
        input_tokens = max(embedding_response.input_tokens or 0, 0)

        # Mapping of Gemini embedding models to internal service identifiers
        GEMINI_EMBEDDING_MODEL_MAP = {
            "gemini-embedding-001": "GeminiEmbeddingV1",
            "gemini-embedding-2-preview": "GeminiEmbeddingV2Preview",
        }

        # Resolve service type based on model name
        service_type = GEMINI_EMBEDDING_MODEL_MAP.get(model_name)

        # Skip unsupported models and zero-token calls instead of posting an invalid entry
        if not service_type or input_tokens <= 0:
            logger.warning(f"No embedding BYOK usage recorded for model {embedding_request.model}.")
            return []

        # Resolve the vault credential name for attribution
        credential_name = resolve_credential_name(
            embedding_request.credential_name,
            jwt=jwt,
            provider=embedding_request.provider,
            model=embedding_request.model,
            capability="embedding",
        )

        # Build and return usage payload
        return [{
            "ServiceType": service_type,
            "Provider": embedding_request.provider,
            "Model": embedding_request.model,
            "ConsumedUnit": input_tokens,
            "UnitType": "Tokens",
            "CredentialName": credential_name,
            "RefType": embedding_request.reference_type,
            "RefId": embedding_request.reference_id,
            "RefName": embedding_request.reference_name,
            "Action": embedding_request.action,
            "TriggeredByAgent": None,
            "SpaceId": space_id,
        }]
