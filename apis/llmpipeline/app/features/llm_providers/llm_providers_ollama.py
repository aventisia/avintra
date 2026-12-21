# Ollama LLM Provider implementation
import json
import time
from app.features.auth.authenticated_user import User
import httpx
from datetime import datetime, timezone
from app.core.config import settings
from app.core.logger import log_exception, logger
from app.features.llm_providers.llm_providers_schemas import EmbeddingRequest, EmbeddingResponse, LLMChunkResponse, LLMRequest, LLMResponse
from app.features.llm_providers.llm_providers_utils import extract_json_from_llm_response
from .llm_providers_base import BaseLLMProvider
from datetime import datetime
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from app.core.vault_credential_manager import VaultCredentialManager
from app.core.credit_manager import CreditManagerService
from app.core.byok_usage_manager import ByokUsageManager
from app.features.litellm.core.credit_utils import agent_has_fixed_credits
from app.features.litellm.core.credentials import is_byok, resolve_credential_name
from fastapi import HTTPException
from app.utils.file_converter_utils import file_to_base64

class OllamaProvider(BaseLLMProvider):
    # Constructor: To initialize API URL and key
    def __init__(self, api_url: str = settings.OLLAMA_API_URL, api_key: str = settings.OLLAMA_API_KEY):
        self.api_url = api_url
        self.api_key = api_key

    # Method: Generate a response from the LLM
    async def generate_llm_response(self, llm_request: LLMRequest, user: User):
        logger.info(f"[NO STREAMING] Prompt sent to Ollama provider with model: {llm_request.model}")
    
        if is_byok(llm_request.credential_name):
            vault_credential_manager = VaultCredentialManager()

            # Fetch the credentials from the vault credential using the credential NAME, tenant, and JWT
            logger.info(f"Fetching credentials from vault credential for credential name: {llm_request.credential_name}")
            credential = vault_credential_manager.get_vault_credential_secret_by_name(
                credential=llm_request.credential_name,
                jwt=user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
                provider=llm_request.provider,
                model=llm_request.model,
                capability="text",
            )

            if credential:
                # Update the API URL and key from the vault credential
                self.api_url = credential.get("data", {}).get("Url", self.api_url)
                self.api_key = credential.get("data", {}).get("ApiKey", self.api_key)
                logger.info("BYOK credentials successfully applied.")
            else:
                logger.error(f"BYOK enabled but no valid credentials found for credential: {llm_request.credential_name}")
                raise HTTPException(
                    status_code=400,
                    detail=f"No valid credentials found for the provided credential '{llm_request.credential_name}'. Verify the provider and that you have it in the current environment.",
                )
        else:
            # If BYOK is not enabled, check the user's credits
            credential_manager = CreditManagerService()

            if not credential_manager.has_sufficient_credits(task="ollama", jwt=user.access_token):
                logger.warning(f"Insufficient credits for Ollama task, user: {user.username}")
                raise HTTPException(status_code=400, detail="Insufficient credits to continue. Please top up your credits.")

        # Initialize
        response_data = {}
        default_llm_response_obj = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()

        # Get request payload and headers
        request_payload, request_headers = self._create_request_payload_and_headers(llm_request)
        
        # Set a long timeout for potentially lengthy responses
        timeout = httpx.Timeout(600.0) # 10 minutes
        
        # Send request to Ollama API
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    self.api_url,
                    json=request_payload,
                    headers=request_headers,
                )
                
                # Handle response
                response.raise_for_status()
                response_data = response.json()
                
                # Log response data for debugging (pretty-printed for readability)
                logger.info(f"Ollama response data:\n{json.dumps(response_data, indent=2)}")
                
                # Handle is_json_output if requested
                if llm_request.is_json_output:
                    output = extract_json_from_llm_response(response_data.get("message", {}).get("content", ""))
                else:
                    output = response_data.get("message", {}).get("content", "")
                    
                # Return final llm response
                return self._create_final_llm_response(
                    llm_request,
                    default_llm_response_obj,
                    start_time,
                    output,
                    user.access_token,
                    response_data,
                    user.space_id,
                )
                
        except Exception as e:
            log_exception(logger, e, "Ollama llm transactional request error: ", response_data.get('error', '')) # TODO: response_data may not have 'error' key. Not clearly documented in Ollama API docs.
            default_llm_response_obj.error = f"Failed to generate response: {e}"
            return default_llm_response_obj

    # Method: Streaming response generator for Ollama
    async def stream_llm_response(self, llm_request: LLMRequest, job_id: str, user: User):
        logger.info(f"[STREAMING] Prompt sent to Ollama provider with model: {llm_request.model}")
        
        if is_byok(llm_request.credential_name):
            vault_credential_manager = VaultCredentialManager()

            # Fetch the credentials from the vault credential using the credential NAME, tenant, and JWT
            logger.info(f"Fetching credentials from vault credential for credential name: {llm_request.credential_name}")
            credential = vault_credential_manager.get_vault_credential_secret_by_name(
                credential=llm_request.credential_name,
                jwt=user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
                provider=llm_request.provider,
                model=llm_request.model,
                capability="text",
            )

            if credential:
                # Update the API URL and key from the vault credential
                self.api_url = credential.get("data", {}).get("Url", self.api_url)
                self.api_key = credential.get("data", {}).get("ApiKey", self.api_key)
                logger.info("BYOK credentials successfully applied.")
            else:
                logger.error(f"BYOK enabled but no valid credentials found for credential: {llm_request.credential_name}")
                raise HTTPException(
                    status_code=400,
                    detail=f"No valid credentials found for the provided credential '{llm_request.credential_name}'. Verify the provider and that you have it in the current environment.",
                )
        else:
            # If BYOK is not enabled, check the user's credits
            credential_manager = CreditManagerService()

            if not credential_manager.has_sufficient_credits(task="ollama", jwt=user.access_token):
                logger.warning(f"Insufficient credits for Ollama task, user: {user.username}")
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
        
        # Send streaming request to Ollama API
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST",
                    self.api_url,
                    json=request_payload,
                    headers=request_headers,
                ) as response:
                    # Handle response
                    response.raise_for_status()
                    
                    # Stream response lines from Ollama API
                    async for line in response.aiter_lines():
                        # Check for job cancellation
                        if job_id not in active_llm_jobs:
                            logger.info(f"Job {job_id} cancelled. Stopping Ollama stream.")
                            break
                        
                        # Skip empty lines
                        if not line.strip():
                            continue
                        
                        # Get content from chunk and yield as LLMChunkResponse
                        try:
                            # Parse JSON line and get chunk content
                            chunk = json.loads(line)
                            is_done = chunk.get("done", False)
                            chunk_content = chunk.get("message", {}).get("content", "")
                            
                            # Break if done and yield the final llm response
                            if is_done:
                                output = extract_json_from_llm_response(buffer_output) if llm_request.is_json_output else ""
                                final_llm_response = self._create_final_llm_response(
                                    llm_request,
                                    default_llm_response_obj,
                                    start_time,
                                    output,
                                    user.access_token,
                                    chunk,
                                    user.space_id,
                                )
                                yield final_llm_response.model_dump_json() + "\n"
                                break
                            
                            # Stream chunk content if available
                            if chunk_content:
                                buffer_output += chunk_content # Accumulate output in buffer for json/structured output
                                if not llm_request.is_json_output:
                                    chunk_response.output = chunk_content
                                    yield chunk_response.model_dump_json() + "\n"
                        except Exception as chunk_exc:
                            logger.warning(f"[STREAMING] Failed to parse stream chunk: {chunk_exc}")
        except Exception as e:
            log_exception(logger, e, "Ollama provider stream error")
            yield f"Failed to generate response: {e}"
            
    # Helper: Create request payload and headers
    def _create_request_payload_and_headers(self, llm_request: LLMRequest) -> tuple:

        messages = []

        # Convert LLMMessage objects to dicts if input is a list
        if llm_request.files and len(llm_request.files) > 0 and isinstance(llm_request.input, str):
            # IMPORTANT Note: If files are present, they will be included in the messages only if the input is a string.
            # Basically we are assuming a single request to do OCR or image captioning.
            # In case of llm_request.input is a list of messages, assuming user has already included images array in the messages.
            # TODO: Testing is pending for files + messages both being sent together.
            # If input is a string and files are provided
            if llm_request.files and isinstance(llm_request.input, str):
                # Add the text input as the first message
                messages.append({"role": "user", "content": llm_request.input})

                # Process each file
                for file_data in llm_request.files:
                    # Determine filename
                    filename = getattr(file_data, "filename", "file_from_base64")

                    # Convert to base64
                    base64_uri = file_to_base64(file_data)
                    if not base64_uri:
                        continue  # skip invalid files

                    # Extract MIME type and pure base64 data
                    if base64_uri.startswith("data:"):
                        mime_type = base64_uri.split(";")[0].replace("data:", "")
                        encoded_content = base64_uri.split(",")[1]
                    else:
                        mime_type = "application/octet-stream"
                        encoded_content = base64_uri

                    # Determine type for Ollama
                    if mime_type.startswith("image/"):
                        content_item = {"images": [{"type": "base64", "mime_type": mime_type, "data": encoded_content, "filename": filename}]}
                    else:
                        content_item = {"files": [{"type": "base64", "mime_type": mime_type, "data": encoded_content, "filename": filename}]}

                    # Add file content to messages
                    messages.append({"role": "user", **content_item})            
        elif isinstance(llm_request.input, str):
            messages = [{"role": "user", "content": llm_request.input}]
        elif isinstance(llm_request.input, list):
            messages = [msg.model_dump() if hasattr(msg, 'model_dump') else msg for msg in llm_request.input]
        else:
            raise ValueError("Invalid input format. Must be string or list of messages.")

        # Build request payload and headers
        request_payload = {
            "model": llm_request.model,
            "messages": messages,
            "options": {},
            "stream": llm_request.stream
        }
        request_headers = {
            "Content-Type": "application/json"
        }
        
        # If API key is set, include it in headers
        if self.api_key:
            request_headers["API-KEY"] = self.api_key
            
        # If is_json_output is True, set the format to JSON Mode
        if llm_request.is_json_output:
            request_payload["format"] = "json"
            
        # If json_schema is provided, update the format to json_schema
        if llm_request.json_schema:
            request_payload["format"] = json.loads(llm_request.json_schema) if isinstance(llm_request.json_schema, str) else llm_request.json_schema
        
        # If max_output_tokens is provided and greater than 0 (in python 0 is falsy), include it in the payload
        if llm_request.max_output_tokens:
            request_payload["options"]["num_predict"] = llm_request.max_output_tokens       

        # Return both payload and headers
        return request_payload, request_headers
    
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
     
    # Helper: Create final llm_response object with actual values
    def _create_final_llm_response(self, llm_request:LLMRequest, default_llm_response_obj: LLMResponse, start_time: float, output: str, jwt: str, response_data, space_id: str = None) -> LLMResponse: 
        # Create a copy of the default llm_response_obj
        llm_response = default_llm_response_obj   
        
        # End Time. To Get total time taken for LLM response
        end_time = time.perf_counter()
        
        # Get created_at from response and convert to datetime
        created_at_datetime = datetime.fromisoformat(response_data.get("created_at").replace('Z', '+00:00'))
        
        # Get ollama done_reason
        done_reason = response_data.get("done_reason") if response_data.get("done_reason") else None
        
        # Update llm_response with actual values
        llm_response.output = output
        llm_response.status = self._map_ollama_done_reason_to_status(done_reason)
        llm_response.finish_reason = self._map_ollama_done_reason_to_finish_reason(done_reason)
        llm_response.created_on = created_at_datetime
        llm_response.time_taken = round(end_time - start_time, 2)
        llm_response.input_tokens = response_data.get("prompt_eval_count", 0)
        llm_response.input_cached_tokens = 0 # Ollama does not provide cached tokens info
        llm_response.output_tokens = response_data.get("eval_count", 0)
        llm_response.output_reasoning_tokens = 0 # Ollama does not provide reasoning tokens info

        if not is_byok(llm_request.credential_name):
            # Skip token-based deduction when the agent has a fixed-credits override.
            if agent_has_fixed_credits(llm_request.ref_id, jwt):
                logger.debug(f"Skipping platform credit usage for agent {llm_request.ref_id} (fixed credits).")
                return llm_response

            # Prepare the credit usage data
            credit_usage_data = []
            if (llm_response.input_tokens or 0) > 0:
                credit_usage_data.append({
                    "ServiceType": "CustomInputService",
                    "ConsumedUnit": llm_response.input_tokens,
                    "RefType": llm_request.ref_type,
                    "RefId": llm_request.ref_id,
                    "RefName": llm_request.ref_name,
                    "Action": llm_request.action,
                    "TriggeredByAgent": llm_request.ref_name,
                    "SpaceId": space_id
                })
            if (llm_response.output_tokens or 0) > 0:
                credit_usage_data.append({
                    "ServiceType": "CustomOutputService",
                    "ConsumedUnit": llm_response.output_tokens,
                    "RefType": llm_request.ref_type,
                    "RefId": llm_request.ref_id,
                    "RefName": llm_request.ref_name,
                    "Action": llm_request.action,
                    "TriggeredByAgent": llm_request.ref_name,
                    "SpaceId": space_id
                })

            if not credit_usage_data:
                logger.debug(f"No credit usage to post for request ID {llm_request.ref_id}.")
                return llm_response

            # Initialize the CreditManagerService
            credit_manager = CreditManagerService()

            # Post the credit usage data
            try:
                credit_manager.post_credit_usage(task="ollama", request=credit_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted credit usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post credit usage data for request ID {llm_request.ref_id}. Error: {str(e)}")
                raise HTTPException(status_code=500, detail=f"Failed to post credit usage: {str(e)}")

        else:
            try:
                byok_usage_data = self._build_ollama_byok_usage(llm_request, llm_response, space_id, jwt)

                if not byok_usage_data:
                    logger.debug(f"No BYOK usage to post for request ID {llm_request.ref_id}.")
                    return llm_response

                byok_manager = ByokUsageManager()

                byok_manager.post_byok_usage(task="ollama", request=byok_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted BYOK usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post BYOK usage data for request ID {llm_request.ref_id}. Error: {str(e)}")

        # Return the final llm_response
        return llm_response

    def _build_ollama_byok_usage(self, llm_request: LLMRequest, llm_response: LLMResponse, space_id: str = None, jwt: str = None):
        input_tokens = max(llm_response.input_tokens or 0, 0)
        output_tokens = max(llm_response.output_tokens or 0, 0)

        # Resolve the vault credential name for attribution
        credential_name = resolve_credential_name(
            llm_request.credential_name,
            jwt=jwt,
            provider=llm_request.provider,
            model=llm_request.model,
            capability="text",
        )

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

        entries = []
        if input_tokens > 0:
            entries.append(build_entry("CustomInputService", input_tokens))
        if output_tokens > 0:
            entries.append(build_entry("CustomOutputService", output_tokens))

        return entries

    # Helper: Map Ollama done_reason to LLMResponse status
    def _map_ollama_done_reason_to_status(self, done_reason: str) -> str:
        mapping = {
            "stop": "completed",
            "length": "incomplete",
            "error": "failed",
            "cancelled": "cancelled"
        }
        return mapping.get(done_reason, "incomplete")
    
    # Helper: Map ollama done_reason to LLMResponse finish_reason compatible with OpenAI finish_reason
    def _map_ollama_done_reason_to_finish_reason(self, done_reason: str) -> str:
        mapping = {
            "length": "max_output_tokens",
        }
        return mapping.get(done_reason, None)

    # Method: Generate embeddings via Ollama
    async def generate_embeddings(self, embedding_request: EmbeddingRequest, user: User):
        logger.info(f"[EMBEDDING] Request sent to Ollama with model: {embedding_request.model}")

        # Handle BYOK or credits (same as LLM)
        if is_byok(embedding_request.credential_name):
            vault_credential_manager = VaultCredentialManager()
            credential = vault_credential_manager.get_vault_credential_secret_by_name(
                credential=embedding_request.credential_name,
                jwt=user.access_token,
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

            self.api_url = credential.get("data", {}).get("Url", self.api_url)
            self.api_key = credential.get("data", {}).get("ApiKey", self.api_key)

        else:
            credit_mgr = CreditManagerService()
            if not credit_mgr.has_sufficient_credits("ollama", user.access_token):
                raise HTTPException(400, "Insufficient credits")

        start_time = time.perf_counter()

        payload = {
            "model": embedding_request.model,
            "prompt": embedding_request.input
        }

        headers = {
            "Content-Type": "application/json"
        }

        if self.api_key:
            headers["API-KEY"] = self.api_key

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as client:
                response = await client.post(
                    f"{self.api_url}/api/embeddings",
                    json=payload,
                    headers=headers
                )

                response.raise_for_status()
                response_data = response.json()

                embeddings = [response_data.get("embedding")]

                end_time = time.perf_counter()

                # Ollama does NOT give tokens → estimate
                estimated_tokens = self._estimate_tokens(embedding_request.input)

                embedding_response = EmbeddingResponse(
                    provider=embedding_request.provider,
                    model=embedding_request.model,
                    embeddings=embeddings,
                    created_on=datetime.now(timezone.utc),
                    time_taken=round(end_time - start_time, 2),
                    input_tokens=estimated_tokens,
                    credential_name=embedding_request.credential_name,
                    status="completed"
                )

                # Credit usage
                if not is_byok(embedding_request.credential_name):
                    credit_usage = self._build_ollama_embedding_credit_usage(
                        embedding_request,
                        embedding_response,
                        user.space_id
                    )

                    credit_manager = CreditManagerService()
                    credit_manager.post_credit_usage(
                        task="ollama",
                        request=credit_usage,
                        jwt=user.access_token
                    )

                else:
                    byok_usage = self._build_ollama_embedding_byok_usage(
                        embedding_request,
                        embedding_response,
                        user.space_id,
                        user.access_token
                    )

                    byok_manager = ByokUsageManager()
                    try:
                        if byok_usage:
                            byok_manager.post_byok_usage(
                                task="ollama",
                                request=byok_usage,
                                jwt=user.access_token
                            )
                            logger.debug("Embedding BYOK usage posted successfully.")
                    except Exception as e:
                        logger.error(f"Failed to post embedding BYOK usage: {str(e)}")

                return embedding_response

        except Exception as e:
            log_exception(logger, e, "Ollama embedding error")

            return EmbeddingResponse(
                provider=embedding_request.provider,
                model=embedding_request.model,
                embeddings=[],
                status="failed",
                error=str(e)
            )
        
    def _build_ollama_embedding_credit_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
    ):
        model_name = (embedding_request.model or "").strip().lower()

        input_tokens = max(embedding_response.input_tokens or 0, 0)

        # Map models (customize as needed)
        MODEL_MAP = {
            "nomic-embed-text": "OllamaNomicEmbedding",
            "mxbai-embed-large": "OllamaMxbaiEmbedding",
        }

        service_type = MODEL_MAP.get(model_name)

        if not service_type:
            normalized = "".join(part.capitalize() for part in model_name.split("-"))
            service_type = f"{normalized}Embedding"

        return [{
            "ServiceType": service_type,
            "ConsumedUnit": input_tokens,
            "RefType": embedding_request.reference_type,
            "RefId": embedding_request.reference_id,
            "RefName": embedding_request.reference_name,
            "Action": "embedding",
            "TriggeredByAgent": None,
            "SpaceId": space_id,
        }]

    def _build_ollama_embedding_byok_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
        jwt: str = None,
    ):
        model_name = (embedding_request.model or "").strip().lower()

        input_tokens = max(embedding_response.input_tokens or 0, 0)

        if input_tokens <= 0:
            return []

        # Map models (customize as needed)
        MODEL_MAP = {
            "nomic-embed-text": "OllamaNomicEmbedding",
            "mxbai-embed-large": "OllamaMxbaiEmbedding",
        }

        service_type = MODEL_MAP.get(model_name)

        if not service_type:
            normalized = "".join(part.capitalize() for part in model_name.split("-"))
            service_type = f"{normalized}Embedding"

        # Resolve the vault credential name for attribution
        credential_name = resolve_credential_name(
            embedding_request.credential_name,
            jwt=jwt,
            provider=embedding_request.provider,
            model=embedding_request.model,
            capability="embedding",
        )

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
            "Action": "embedding",
            "TriggeredByAgent": None,
            "SpaceId": space_id,
        }]