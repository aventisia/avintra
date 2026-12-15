# OpenAI LLM Provider implementation. Watch YT video for details on OpenAI new Responses APIs: https://www.youtube.com/watch?v=0pGxoubWI6s
import json
import time
from app.features.llm_providers.chat_agent_response_schema import CHAT_AGENT_RESPONSE_SCHEMA
from app.features.llm_providers.services.tool_execution_service import ToolExecutionService
from app.features.llm_providers.services.tool_schema_generator_service import ToolSchemaGeneratorService
from app.features.llm_providers.services.tool_call_extractor import ToolCallExtractor
from app.features.auth.authenticated_user import User
import httpx
from datetime import datetime, timezone
from app.core.config import settings
from app.core.http_clients import async_httpx_client
from app.core.logger import log_exception, logger
from app.features.llm_providers.llm_providers_schemas import ChatAgentResponse, EmbeddingRequest, EmbeddingResponse, LLMChunkResponse, LLMRequest, LLMResponse
from app.features.llm_providers.llm_providers_utils import extract_json_from_llm_response, extract_error_message,  _file_input_filename
from .llm_providers_base import BaseLLMProvider
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from fastapi import HTTPException
from app.core.vault_credential_manager import VaultCredentialManager
from app.core.credit_manager import CreditManagerService
from app.core.byok_usage_manager import ByokUsageManager
from app.features.litellm.core.credit_utils import agent_has_fixed_credits
from app.features.litellm.core.credentials import is_byok, resolve_credential_name
from app.utils.file_converter_utils import file_to_base64

class OpenAIProvider(BaseLLMProvider):
    # Constructor: To initialize API URL and key
    def __init__(self, api_url: str = settings.OPENAI_API_URL, api_key: str = settings.OPENAI_API_KEY):
        self._default_api_url = api_url
        self.api_url = api_url
        self.api_key = api_key

    def _apply_byok_credential(self, credential_data: dict, credential_name: str) -> None:
        api_key = credential_data.get("ApiKey")
        if not api_key:
            raise HTTPException(
                status_code=400,
                detail=f"BYOK credential '{credential_name}' is missing an API key.",
            )
        self.api_url = (
            credential_data.get("Url")
            or credential_data.get("Host")
            or self._default_api_url
        )
        self.api_key = api_key

    # Method: Generate a response from the LLM
    async def generate_llm_response(self, llm_request: LLMRequest, user: User):
        logger.debug(f"[NO STREAMING] Prompt sent to OpenAI provider with model: {llm_request.model}")
        
        if is_byok(llm_request.credential_name):
            vault_credential_manager = VaultCredentialManager()

            # Fetch the credentials from the vault credential using the credential NAME, tenant, and JWT
            logger.debug(f"Fetching credentials from vault credential for credential name: {llm_request.credential_name}")
            credential = vault_credential_manager.get_vault_credential_secret_by_name(
                credential=llm_request.credential_name,
                jwt=user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
            )

            if credential:
                # Update the API URL and key from the vault credential
                credential_data = credential.get("data") or credential
                self._apply_byok_credential(credential_data, llm_request.credential_name)
                logger.debug("BYOK credentials successfully applied.")
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"No valid credentials found for the provided credential '{llm_request.credential_name}'. Verify the name and that you have access in the '{user.env_type}' environment.",
                )
        else:
            credential_manager = CreditManagerService()

            if not credential_manager.has_sufficient_credits(task="openai", jwt=user.access_token):
                raise HTTPException(status_code=400, detail="Insufficient credits to continue. Please top up your credits.")

        # Initialize
        response_data = {}
        default_llm_response_obj = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()
        
        # Get request payload and headers
        request_payload, request_headers = self._create_request_payload_and_headers(llm_request, user)
        
        # Set a long timeout for potentially lengthy responses
        timeout = httpx.Timeout(600.0) # 10 minutes
        
        # Send request to OpenAI API
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    f"{self.api_url.rstrip('/')}/responses",
                    json=request_payload,
                    headers=request_headers,
                )
                
                # Validate the HTTP response and raise an exception for non-2xx status codes
                response.raise_for_status()

                # Convert the OpenAI Responses API result into a Python dictionary
                response_data = response.json()

                # Initialize the final output container
                raw_output = None

                # Extract any tool calls generated by the model
                # Example: function calls, API requests, workflow actions, etc.
                tool_calls = ToolCallExtractor.extract_openai_tool_calls(
                    response_data
                )

                # Extract the assistant's textual response from the OpenAI Responses API payload
                conversation = self._extract_output_text_from_response(
                    response_data
                )

                # Tool execution flow
                if tool_calls:

                    # Execute all requested tools and collect their results
                    tool_outputs = await ToolExecutionService.execute_tool_calls(
                        tool_calls,
                        llm_request,
                        user
                    )

                    # Build a standardized chat-agent response:
                    # {
                    #     "text": "...",
                    #     "tools": [...],
                    #     "followup_messages": [...]
                    # }
                    raw_output = self._build_chat_agent_output(
                        conversation=conversation,
                        tool_outputs=tool_outputs
                    )

                # Dynamic action flow (no tools were invoked)
                elif llm_request.generate_followup_messages:

                    # Parse the structured JSON response generated by the model and normalize it into the standard chat-agent format
                    raw_output = self._build_chat_agent_output(
                        conversation=conversation,
                        tool_outputs=[]
                    )

                # Standard text response flow
                else:

                    # Return the assistant response as plain text
                    raw_output = conversation

                # Log response data for debugging (pretty-printed for readability)
                logger.debug("OpenAI response data:\n%s", json.dumps(response_data, indent=2))
                
                # Handle is_json_output if requested
                output = extract_json_from_llm_response(raw_output) if llm_request.is_json_output else raw_output
                
                # Return final llm response
                return self._create_final_llm_response(llm_request, default_llm_response_obj, start_time, output, user.access_token, response_data, user.space_id)
        except Exception as e:
            error_context = ""
            if "response_data" in locals() and isinstance(response_data, dict):
                error_context = response_data.get("error", "")

            log_exception(
                logger,
                e,
                "OpenAI llm transactional request error: ",
                error_context,
            )

            default_llm_response_obj.status = "failed"
            default_llm_response_obj.finish_reason = "error"
            default_llm_response_obj.error = extract_error_message(e)
            default_llm_response_obj.created_on = datetime.now(timezone.utc)
            default_llm_response_obj.time_taken = round(time.perf_counter() - start_time, 2)

            return default_llm_response_obj

    # Method: Streaming response generator for OpenAI
    async def stream_llm_response(self, llm_request: LLMRequest, job_id: str, user: User):
        logger.debug(f"[STREAMING] Prompt sent to OpenAI provider with model: {llm_request.model}")

        if is_byok(llm_request.credential_name):
            vault_credential_manager = VaultCredentialManager()

            # Fetch the credentials from the vault credential using the credential NAME, tenant, and JWT
            logger.debug(f"Fetching credentials from vault credential for credential name: {llm_request.credential_name}")
            credential = vault_credential_manager.get_vault_credential_secret_by_name(
                credential=llm_request.credential_name,
                jwt=user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
            )

            if credential:
                # Update the API URL and key from the vault credential
                credential_data = credential.get("data") or credential
                self._apply_byok_credential(credential_data, llm_request.credential_name)
                logger.debug("BYOK credentials successfully applied.")
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"No valid credentials found for the provided credential '{llm_request.credential_name}'. Verify the provider and that you have it in the current environment.",
                )
        else:
            credential_manager = CreditManagerService()

            if not credential_manager.has_sufficient_credits(task="openai", jwt=user.access_token):
                raise HTTPException(status_code=400, detail="Insufficient credits to continue. Please top up your credits.")

        # Initialize
        chunk_response = LLMChunkResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output=""
        )
        buffer_output = ""  # Buffer to accumulate output if is_json_output is True
        default_llm_response_obj = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()
        
        # Get request payload and headers
        request_payload, request_headers = self._create_request_payload_and_headers(llm_request)
        
        # Set a long timeout for potentially lengthy responses
        timeout = httpx.Timeout(600.0) # 10 minutes
        
        # Send streaming request to OpenAI API
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST",
                    f"{self.api_url.rstrip('/')}/responses",
                    json=request_payload,
                    headers=request_headers,
                ) as response:
                    # Handle response
                    response.raise_for_status()
                    
                    # Stream response lines from OpenAI API
                    async for line in response.aiter_lines():
                        # Check for job cancellation
                        if job_id not in active_llm_jobs:
                            logger.debug(f"Job {job_id} cancelled. Stopping OpenAI stream.")
                            break
                        
                        # Process each line
                        line = line.strip()
                        if not line.startswith("data:"):
                            continue  # Skip event lines and others

                        # Get content from chunk and yield as LLMChunkResponse
                        try:
                            json_str = line[len("data:"):].strip() # Remove the 'data:' prefix
                            chunk = json.loads(json_str)
                            chunk_delta = chunk.get("delta", "")
                            event_type = chunk.get("type")
                            
                            # Adjust event_type to remove "response." prefix if present
                            if event_type and event_type.startswith("response."):
                                event_type = event_type.replace("response.", "")
                            
                            # Break if completed and yield the final llm response
                            if event_type in ("completed", "incomplete", "failed"):
                                full_response = chunk.get("response", {})
                                
                                # Extract output text using robust helper method
                                raw_output = self._extract_output_text_from_response(full_response)
                                
                                # Handle is_json_output if requested
                                output = extract_json_from_llm_response(raw_output) if llm_request.is_json_output else raw_output
                                
                                final_llm_response = self._create_final_llm_response(llm_request, default_llm_response_obj, start_time, output, user.access_token, full_response, user.space_id)
                                yield final_llm_response.model_dump_json() + "\n"
                                break
                            
                            # Stream chunk delta if available
                            if event_type == "output_text.delta" and chunk_delta:
                                buffer_output += chunk_delta # Accumulate output in buffer for json/structured output
                                if not llm_request.is_json_output:
                                    chunk_response.output = chunk_delta
                                    yield chunk_response.model_dump_json() + "\n"
                        except Exception as chunk_exc:
                            log_exception(logger, chunk_exc, f"[STREAMING] Failed to parse OpenAI stream chunk: {chunk_exc}")
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, "OpenAI provider stream error")
            default_llm_response_obj.status = "failed"
            default_llm_response_obj.finish_reason = "error"
            default_llm_response_obj.error = extract_error_message(e)
            default_llm_response_obj.created_on = datetime.now(timezone.utc)
            default_llm_response_obj.time_taken = round(time.perf_counter() - start_time, 2)
            
            yield default_llm_response_obj.model_dump_json() + "\n"
            
            
    # async def _post_response(
    #         self,
    #         client: httpx.AsyncClient,
    #         payload: dict,
    #         headers: dict,
    #     ) -> dict:

    #         response = await client.post(
    #             f"{self.api_url}/responses",
    #             json=payload,
    #             headers=headers,
    #         )

    #         response.raise_for_status()

    #         return response.json()
    
    # Helper: Create request payload and headers
    def _create_request_payload_and_headers(self, llm_request: LLMRequest, user: User=None) -> tuple:
        
        # Convert LLMMessage objects to dicts if input is a list
        if isinstance(llm_request.input, str):
            input_serialized = [{"role": "user", "content": [{"type": "input_text", "text": llm_request.input}]}]
        elif isinstance(llm_request.input, list):
            input_serialized = [msg.model_dump() if hasattr(msg, 'model_dump') else msg for msg in llm_request.input]
        else:
            raise ValueError("Invalid input format. Must be string or list of messages.")

        if llm_request.tool_config:

            has_system_prompt = any(
                msg.get("role") == "assistant"
                for msg in input_serialized
            )

            if not has_system_prompt:

                input_serialized.insert(0, {
                    "role": "assistant",
                    "content": "if you don't know the answer, say you don't know. try to get from context if not ask user required arguments if not provided. use tools only when necessary."
                })

        # Build request payload and headers
        request_payload = {
            "model": llm_request.model,
            "input": input_serialized, # Can be string or list of messages (as dicts)
            "temperature": llm_request.temperature,
            "top_p": llm_request.top_p,
            "stream": llm_request.stream,
            "store": False # Disabling openai parameter to store the generated model response for later retrieval via API.
        }

        if llm_request.is_chat_agent and llm_request.generate_followup_messages:
            request_payload["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": "chat_agent_response",
                    "schema": CHAT_AGENT_RESPONSE_SCHEMA,
                    "strict": True
                }
            }

        if llm_request.tool_config:
            request_payload["tools"] = (
                ToolSchemaGeneratorService.generate_tools(
                    llm_request.tool_config
                )  
            )
            request_payload["tool_choice"] = "auto"
            
        request_headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }
        
        # If json_schema is provided, set up text as per OpenAI API
        if llm_request.json_schema:
            schema = json.loads(llm_request.json_schema) if isinstance(llm_request.json_schema, str) else llm_request.json_schema
            request_payload["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": "strict_json_schema",
                    "schema": schema,
                    "strict": True
                }
            }
            
        # If max_output_tokens is provided and greater than 0 (in python 0 is falsy), include it in the payload
        if llm_request.max_output_tokens:
            request_payload["max_output_tokens"] = llm_request.max_output_tokens
        
        # Add files if any are provided
        if llm_request.files:
            # Files must be attached to a user message with a list content. Prefer the
            # last user message; fall back to the first input message and normalize its
            # content to a list if necessary.
            target_message = None
            target_index = 0
            for idx, msg in enumerate(request_payload["input"]):
                if msg.get("role") == "user":
                    target_message = msg
                    target_index = idx
                    break

            if target_message is None:
                # No user message found; create one so files have a place to attach.
                request_payload["input"].append({"role": "user", "content": []})
                target_index = len(request_payload["input"]) - 1

            # Ensure content is a list (some message dicts may have string content).
            content = request_payload["input"][target_index].get("content")
            if isinstance(content, str):
                request_payload["input"][target_index]["content"] = [{"type": "input_text", "text": content}]
            elif not isinstance(content, list):
                request_payload["input"][target_index]["content"] = []

            for file_data in llm_request.files:
                # Convert to base64 URI
                base64_uri = file_to_base64(file_data)
                if not base64_uri:
                    continue  # skip invalid files

                filename = _file_input_filename(file_data, default="file_from_base64")

                if base64_uri.startswith("data:image/"):
                    request_payload["input"][target_index]["content"].append({
                        "type": "input_image",
                        "image_url": base64_uri
                    })
                else:
                    request_payload["input"][target_index]["content"].append({
                        "type": "input_file",
                        "filename": filename,
                        "file_data": base64_uri
                    })

        # Return both payload and headers
        return request_payload, request_headers
    
    # Helper: Extract output text from OpenAI response structure
    def _extract_output_text_from_response(self, response_data: dict) -> str:
        """
        Robustly extract text from OpenAI response by finding the output with type 'message'
        and content with type 'output_text', regardless of their position in the arrays.
        """
        output_array = response_data.get("output", [])
        
        # Find the message object in the output array
        for output_item in output_array:
            if output_item.get("type") == "message":
                content_array = output_item.get("content", [])
                
                # Find the output_text object in the content array
                for content_item in content_array:
                    if content_item.get("type") == "output_text":
                        return content_item.get("text", "")
        
        # Fallback: return empty string if structure not found
        logger.warning("Could not find output_text in OpenAI response structure")
        return ""
    
    # Helper: Create llm_response object with default values
    def _create_initial_llm_response_with_defaults(self, llm_request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output="",
            status=None,
            finish_reason=None,
            temperature=llm_request.temperature,
            top_p=llm_request.top_p,
            stream=llm_request.stream,
            max_output_tokens=llm_request.max_output_tokens,
            is_json_output=llm_request.is_json_output,
            credential_name=llm_request.credential_name,
            error=None
        )
     
    # Helper: Create final llm_response object with actual values
    def _create_final_llm_response(self, llm_request: LLMRequest, default_llm_response_obj: LLMResponse, start_time: float, output: str,jwt: str, response_data, space_id: str = None) -> LLMResponse: 
        # Create a copy of the default llm_response_obj
        llm_response = default_llm_response_obj   
        
        # End Time. To Get total time taken for LLM response
        end_time = time.perf_counter()

        # Get token usage details and incomplete_details if available
        usage = response_data.get("usage", {})
        incomplete_details = response_data.get("incomplete_details") or {}

        # Get token usage details and incomplete_details if available
        usage = response_data.get("usage", {})
        incomplete_details = response_data.get("incomplete_details") or {}

        # Format chat-agent responses into a consistent structure:
        # {
        #     "text": "...",
        #     "tools": [],
        #     "followup_messages": []
        # }
        if llm_request.is_chat_agent:

            # Default response values
            text = ""
            tools = []
            followup_messages = []

            # Handle structured chat-agent response payload
            if isinstance(output, dict):

                # Assistant response text
                text = output.get("text", "")

                # Tool execution results
                tools = output.get("tools", [])

                # Dynamic action suggestions (only applicable when enabled)
                if llm_request.generate_followup_messages:
                    followup_messages = output.get(
                        "followup_messages",
                        []
                    )

            # Handle legacy/plain text responses
            elif isinstance(output, str):
                text = output

            # Handle legacy tool-only responses
            elif isinstance(output, list):
                tools = output

            # Create standardized chat-agent response
            llm_response.output = ChatAgentResponse(
                text=text,
                tools=tools,
                followup_messages=followup_messages
            )

        # Non chat-agent requests return raw output
        else:
            llm_response.output = output

        llm_response.status = response_data.get("status")
        llm_response.finish_reason = incomplete_details.get("reason", None)
        created_at = response_data.get("created_at")
        llm_response.created_on = (
            datetime.fromtimestamp(created_at, tz=timezone.utc)
            if created_at is not None
            else datetime.now(timezone.utc)
        )
        llm_response.time_taken = round(end_time - start_time, 2)
        llm_response.input_tokens = usage.get("input_tokens", 0)
        llm_response.input_cached_tokens = usage.get("input_tokens_details", {}).get("cached_tokens", 0)
        llm_response.output_tokens = usage.get("output_tokens", 0)
        llm_response.output_reasoning_tokens = usage.get("output_tokens_details", {}).get("reasoning_tokens", 0)
        
        if not is_byok(llm_request.credential_name):
            # Skip token-based deduction when the agent has a fixed-credits override.
            if agent_has_fixed_credits(llm_request.ref_id, jwt):
                logger.debug(f"Skipping platform credit usage for agent {llm_request.ref_id} (fixed credits).")
                return llm_response

            credit_usage_data = self._build_gpt_credit_usage(llm_request, llm_response, space_id)

            if not credit_usage_data:
                logger.debug(f"No credit usage to post for request ID {llm_request.ref_id}.")
                return llm_response

            # Initialize the CreditManagerService
            credit_manager = CreditManagerService()

            # Post the credit usage data
            try:
                credit_manager.post_credit_usage(task="openai", request=credit_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted credit usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post credit usage data for request ID {llm_request.ref_id}. Error: {str(e)}")
                raise HTTPException(status_code=500, detail=f"Failed to post credit usage: {str(e)}")

        else:
            try:
                byok_usage_data = self._build_gpt_byok_usage(llm_request, llm_response, space_id, jwt)

                # Initialize the ByokUsageManager
                byok_manager = ByokUsageManager()

                # Post the BYOK usage data
                byok_manager.post_byok_usage(task="openai", request=byok_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted BYOK usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post BYOK usage data for request ID {llm_request.ref_id}. Error: {str(e)}")

        # Return the final llm_response
        return llm_response

    def _build_gpt_credit_usage(self, llm_request: LLMRequest, llm_response: LLMResponse, space_id: str = None):
        """
        Build credit usage specifically for GPT models.

        - Maps model_name → CreditServicesEnum
        - Handles missing/invalid token values safely
        - Supports future models via fallback
        """

        # Normalize model name
        model_name = (llm_request.model or "").strip().lower()

        # Safe token extraction
        input_tokens = max(getattr(llm_response, "input_tokens", 0) or 0, 0)
        output_tokens = max(getattr(llm_response, "output_tokens", 0) or 0, 0)
        cached_tokens = max(getattr(llm_response, "input_cached_tokens", 0) or 0, 0)

        # 3GPT Model → Enum Mapping
        # IMPORTANT: Must match backend enum exactly
        GPT_MODEL_MAP = {
            "gpt-4o-mini": {
                "input": "Gpt4oMiniInput",
                "output": "Gpt4oMiniOutput",
                "cache": "Gpt4oMiniCached",
            },
            "gpt-4o": {
                "input": "Gpt4oInput",
                "output": "Gpt4oOutput",
                "cache": "Gpt4oCached",
            },
            "gpt-5.1": {
                "input": "Gpt51Input",
                "output": "Gpt51Output",
                "cache": "Gpt51Cached",
            },
            "gpt-5-mini": {
                "input": "Gpt5MiniInput",
                "output": "Gpt5MiniOutput",
                "cache": "Gpt5MiniCached",
            },
            "gpt-5-nano": {
                "input": "Gpt5NanoInput",
                "output": "Gpt5NanoOutput",
                "cache": "Gpt5NanoCached",
            },
        }

        # Resolve service mapping 
        # Priority: exact match → safe prefix match
        service_map = GPT_MODEL_MAP.get(model_name)

        if not service_map:
            for key, value in GPT_MODEL_MAP.items():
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

        # Helper to build entry (DRY)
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

    # Helper: Build OpenAI BYOK usage
    def _build_gpt_byok_usage(self, llm_request: LLMRequest, llm_response: LLMResponse, space_id: str = None, jwt: str = None):
        """
        Build BYOK usage specifically for GPT models.

        - Maps model_name → CreditServicesEnum
        - Handles missing/invalid token values safely
        - Carries the vault credential attribution
        """

        # Normalize model name
        model_name = (llm_request.model or "").strip().lower()

        # Safe token extraction
        input_tokens = max(getattr(llm_response, "input_tokens", 0) or 0, 0)
        output_tokens = max(getattr(llm_response, "output_tokens", 0) or 0, 0)
        cached_tokens = max(getattr(llm_response, "input_cached_tokens", 0) or 0, 0)

        # 3GPT Model → Enum Mapping
        # IMPORTANT: Must match backend enum exactly
        GPT_MODEL_MAP = {
            "gpt-4o-mini": {
                "input": "Gpt4oMiniInput",
                "output": "Gpt4oMiniOutput",
                "cache": "Gpt4oMiniCached",
            },
            "gpt-4o": {
                "input": "Gpt4oInput",
                "output": "Gpt4oOutput",
                "cache": "Gpt4oCached",
            },
            "gpt-5.1": {
                "input": "Gpt51Input",
                "output": "Gpt51Output",
                "cache": "Gpt51Cached",
            },
            "gpt-5-mini": {
                "input": "Gpt5MiniInput",
                "output": "Gpt5MiniOutput",
                "cache": "Gpt5MiniCached",
            },
            "gpt-5-nano": {
                "input": "Gpt5NanoInput",
                "output": "Gpt5NanoOutput",
                "cache": "Gpt5NanoCached",
            },
        }

        # Resolve service mapping
        # Priority: exact match → safe prefix match
        service_map = GPT_MODEL_MAP.get(model_name)

        if not service_map:
            for key, value in GPT_MODEL_MAP.items():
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
        credential_name = resolve_credential_name(llm_request.credential_name, jwt=jwt)

        # Helper to build entry (DRY)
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

    # Method: Generate embeddings from OpenAI
    async def generate_embeddings(self, embedding_request: EmbeddingRequest, user: User):
        logger.debug(f"[EMBEDDING] Request sent to OpenAI provider with model: {embedding_request.model}")

        # Handle BYOK (Bring Your Own Key)
        if is_byok(embedding_request.credential_name):
            vault_credential_manager = VaultCredentialManager()

            logger.debug(f"Fetching credentials from vault credential for credential name: {embedding_request.credential_name}")
            credential = vault_credential_manager.get_vault_credential_secret_by_name(
                credential=embedding_request.credential_name,
                jwt=user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
            )

            if credential:
                credential_data = credential.get("data") or credential
                self._apply_byok_credential(
                    credential_data,
                    embedding_request.credential_name,
                )
                logger.debug("BYOK credentials successfully applied.")
            else:
                logger.error("Invalid BYOK credential name")
                raise HTTPException(status_code=400, detail="No valid credentials found.")
        else:
            credit_manager = CreditManagerService()
            if not credit_manager.has_sufficient_credits(task="openai", jwt=user.access_token):
                logger.warning(f"Insufficient credits for embeddings, user: {user.username}")
                raise HTTPException(status_code=400, detail="Insufficient credits.")

        # Initialize
        start_time = time.perf_counter()
        response_data = {}

        # Build request payload
        request_payload = {
            "model": embedding_request.model,
            "input": embedding_request.input,
            "encoding_format": embedding_request.encoding_format
        }

        # Optional params
        if embedding_request.dimensions:
            request_payload["dimensions"] = embedding_request.dimensions

        request_headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }

        timeout = httpx.Timeout(300.0)

        try:
            response = await async_httpx_client().post(
                f"{self.api_url.rstrip('/')}/embeddings",
                json=request_payload,
                headers=request_headers,
                timeout=timeout,
            )

            response.raise_for_status()
            response_data = response.json()

            # Extract embeddings
            embeddings = [item["embedding"] for item in response_data.get("data", [])]

            # Build response
            end_time = time.perf_counter()

            embedding_response = EmbeddingResponse(
                provider=embedding_request.provider,
                model=embedding_request.model,
                embeddings=embeddings,
                created_on=datetime.now(timezone.utc),
                time_taken=round(end_time - start_time, 2),
                input_tokens=response_data.get("usage", {}).get("total_tokens", 0),
                credential_name=embedding_request.credential_name,
                status="completed"
            )

            # Credit consumption (same pattern as LLM)
            if not is_byok(embedding_request.credential_name):
                credit_usage = self._build_embedding_credit_usage(
                    embedding_request,
                    embedding_response,
                    user.space_id
                )

                credit_manager = CreditManagerService()
                try:
                    credit_manager.post_credit_usage(
                        task="openai",
                        request=credit_usage,
                        jwt=user.access_token
                    )
                    logger.debug("Embedding credit usage posted successfully.")
                except Exception as e:
                    logger.error(f"Failed to post embedding credit usage: {str(e)}")
                    raise HTTPException(status_code=500, detail="Credit usage failed")

            else:
                byok_usage = self._build_embedding_byok_usage(
                    embedding_request,
                    embedding_response,
                    user.space_id,
                    user.access_token
                )

                byok_manager = ByokUsageManager()
                try:
                    if byok_usage:
                        byok_manager.post_byok_usage(
                            task="openai",
                            request=byok_usage,
                            jwt=user.access_token
                        )
                    logger.debug("Embedding BYOK usage posted successfully.")
                except Exception as e:
                    logger.error(f"Failed to post embedding BYOK usage: {str(e)}")

            return embedding_response

        except Exception as e:
            log_exception(logger, e, "OpenAI embedding error", response_data.get('error', ''))

            return EmbeddingResponse(
                provider=embedding_request.provider,
                model=embedding_request.model,
                embeddings=[],
                status="failed",
                error=str(e)
            )
        
    def _build_embedding_credit_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
    ):
        """
        Build credit usage payload for embedding requests.

        - Maps model name → internal ServiceType
        - Uses input token count as consumed units
        - Falls back to PascalCase conversion if model is unknown
        - Does NOT assign any default ServiceType if model is empty/invalid
        """

        # Normalize model name to avoid case / whitespace issues
        model_name = (embedding_request.model or "").strip().lower()

        # Ensure token count is always a non-negative integer
        input_tokens = max(embedding_response.input_tokens or 0, 0)

        # Known model → ServiceType mapping
        # Extend this dictionary when adding new supported models
        EMBEDDING_MODEL_MAP = {
            "text-embedding-ada-002": "OpenAIEmbeddingAda002",
            "text-embedding-3-small": "OpenAIEmbedding3Small",
        }

        # Try resolving ServiceType from predefined mapping
        service_type = EMBEDDING_MODEL_MAP.get(model_name)

        # Build and return credit usage payload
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

    def _build_embedding_byok_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
        jwt: str = None,
    ):
        """
        Build BYOK usage payload for OpenAI embedding requests.

        - Mirrors the credit-usage model mapping
        - Uses input token count as the consumed unit
        - Carries the vault credential attribution
        """

        # Normalize model name to avoid case / whitespace issues
        model_name = (embedding_request.model or "").strip().lower()

        # Ensure token count is always a non-negative integer
        input_tokens = max(embedding_response.input_tokens or 0, 0)

        # Known model → ServiceType mapping
        EMBEDDING_MODEL_MAP = {
            "text-embedding-ada-002": "OpenAIEmbeddingAda002",
            "text-embedding-3-small": "OpenAIEmbedding3Small",
        }

        # Try resolving ServiceType from predefined mapping
        service_type = EMBEDDING_MODEL_MAP.get(model_name)

        # Skip unsupported models and zero-token calls instead of posting an invalid entry
        if not service_type or input_tokens <= 0:
            logger.warning(f"No embedding BYOK usage recorded for model {embedding_request.model}.")
            return []

        # Resolve the vault credential name for attribution
        credential_name = resolve_credential_name(embedding_request.credential_name, jwt=jwt)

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

    def _build_chat_agent_output(
        self,
        conversation: str,
        tool_outputs: list | None = None
    ) -> dict:
        """
        Normalize model output into a standard chat-agent format.

        Returns:
        {
            "text": str,
            "tools": list,
            "followup_messages": list
        }
        """

        tool_outputs = tool_outputs or []

        try:
            response_json = json.loads(conversation)

            return {
                "text": response_json.get("text", ""),
                "tools": tool_outputs,
                "followup_messages": response_json.get(
                    "followup_messages",
                    []
                )
            }

        except Exception:

            return {
                "text": conversation,
                "tools": tool_outputs,
                "followup_messages": []
            }
