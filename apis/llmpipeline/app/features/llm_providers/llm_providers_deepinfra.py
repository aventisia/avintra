# DeepInfra LLM Provider implementation (Using OpenAI-compatible HTTP API).
import json
import time
from app.features.auth.authenticated_user import User
import httpx
from datetime import datetime, timezone
from app.core.config import settings
from app.core.logger import log_exception, logger
from app.features.llm_providers.llm_providers_schemas import LLMChunkResponse, LLMRequest, LLMResponse
from app.features.llm_providers.llm_providers_utils import extract_json_from_llm_response, extract_error_message, _file_input_filename
from .llm_providers_base import BaseLLMProvider
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from app.core.vault_credential_manager import VaultCredentialManager
from app.core.credit_manager import CreditManagerService
from app.core.byok_usage_manager import ByokUsageManager
from app.features.litellm.core.credit_utils import agent_has_fixed_credits
from app.features.litellm.core.credentials import is_byok, resolve_credential_name
from fastapi import HTTPException
from app.utils.file_converter_utils import file_to_base64

class DeepInfraProvider(BaseLLMProvider):
    # Constructor: To initialize API URL and key
    def __init__(self, api_url: str = settings.DEEPINFRA_API_URL, api_key: str = settings.DEEPINFRA_API_KEY):
        self.api_url = api_url
        self.api_key = api_key

    # Method: Generate a response from the LLM
    async def generate_llm_response(self, llm_request: LLMRequest, user: User):
        logger.info(f"[NO STREAMING] Prompt sent to DeepInfra provider with model: {llm_request.model}")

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

            if not credential_manager.has_sufficient_credits(task="deepinfra", jwt=user.access_token):
                logger.warning(f"Insufficient credits for DeepInfra task, user: {user.username}")
                raise HTTPException(status_code=400, detail="Insufficient credits to continue. Please top up your credits.")

        # Initialize
        response_data = {}
        default_llm_response_obj = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()

        # Get request payload and headers
        request_payload, request_headers = self._create_request_payload_and_headers(llm_request)
        
        # Set a long timeout for potentially lengthy responses
        timeout = httpx.Timeout(600.0) # 10 minutes
        
        # Send request to DeepInfra API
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
                logger.info(f"DeepInfra response data:\n{json.dumps(response_data, indent=2)}")
                
                # Extract content from the first choice in the choices list
                content = response_data.get("choices", [])[0].get("message", {}).get("content", "")
                
                # Handle is_json_output if requested
                if llm_request.is_json_output:
                    output = extract_json_from_llm_response(content)
                else:
                    output = content
                    
                # Return final llm response
                return self._create_final_llm_response(llm_request, default_llm_response_obj, start_time, output, user.access_token, response_data, user.space_id)
                
        except Exception as e:
            error_context = ""
            if "response_data" in locals() and isinstance(response_data, dict):
                error_context = response_data.get("error", "")

            log_exception(
                logger,
                e,
                "DeepInfra llm transactional request error: ",
                error_context,
            )

            default_llm_response_obj.status = "failed"
            default_llm_response_obj.finish_reason = "error"
            default_llm_response_obj.error = extract_error_message(e)
            default_llm_response_obj.created_on = datetime.now(timezone.utc)
            default_llm_response_obj.time_taken = round(time.perf_counter() - start_time, 2)

            return default_llm_response_obj

    # Method: Streaming response generator for DeepInfra
    async def stream_llm_response(self, llm_request: LLMRequest, job_id: str, user: User):
        logger.info(f"[STREAMING] Prompt sent to DeepInfra provider with model: {llm_request.model}")
        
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

            if not credential_manager.has_sufficient_credits(task="deepinfra", jwt=user.access_token):
                logger.warning(f"Insufficient credits for DeepInfra task, user: {user.username}")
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
        
        # Send streaming request to DeepInfra API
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

                    # Stream response lines from DeepInfra API
                    async for line in response.aiter_lines():

                        # Check for job cancellation
                        if job_id not in active_llm_jobs:
                            logger.info(f"Job {job_id} cancelled.")
                            break
                        # Process each line
                        line = line.strip()
                        if not line.startswith("data:"):
                            continue # Skip event lines and others

                        # Get content from chunk and yield as LLMChunkResponse
                        try:
                            json_str = line[len("data:"):].strip()

                            # skip empty
                            if not json_str or json_str == ",":
                                continue

                            # stop correctly
                            if json_str == "[DONE]":
                                
                                break

                            chunk = json.loads(json_str)

                            choices = chunk.get("choices")
                            if not isinstance(choices, list) or len(choices) == 0:
                                continue

                            choice = choices[0]
                            delta_obj = choice.get("delta", {})

                            if not isinstance(delta_obj, dict):
                                continue

                            chunk_delta = delta_obj.get("content")
                            finish_reason = choice.get("finish_reason")

                            # accumulate output
                            if chunk_delta:
                                buffer_output += chunk_delta

                                if not llm_request.is_json_output:
                                    chunk_response.output = chunk_delta
                                    yield chunk_response.model_dump_json() + "\n"

                            # final response
                            if finish_reason in ("stop", "length", "tool_calls", "content_filter", "failed"):
                                output = (
                                    extract_json_from_llm_response(buffer_output)
                                    if llm_request.is_json_output
                                    else buffer_output
                                )

                                final_llm_response = self._create_final_llm_response(
                                    llm_request,
                                    default_llm_response_obj,
                                    start_time,
                                    output,
                                    user.access_token,
                                    chunk,
                                    user.space_id
                                )

                                yield final_llm_response.model_dump_json() + "\n"
                                break

                        except Exception as chunk_exc:
                            log_exception(logger, chunk_exc, f"[STREAMING] Failed to parse DeepInfra stream chunk: {chunk_exc}")
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, "DeepInfra provider stream error")
            
            default_llm_response_obj.status = "failed"
            default_llm_response_obj.finish_reason = "error"
            default_llm_response_obj.error = extract_error_message(e)
            default_llm_response_obj.created_on = datetime.now(timezone.utc)
            default_llm_response_obj.time_taken = round(time.perf_counter() - start_time, 2)
            
            yield default_llm_response_obj.model_dump_json() + "\n"
        
            
    # Helper: Create request payload and headers
    def _create_request_payload_and_headers(self, llm_request: LLMRequest) -> tuple:

        # Convert LLMMessage objects to dicts if input is a list
        if isinstance(llm_request.input, str):
            messages = [{"role": "user", "content": [{ "type": "text", "text": llm_request.input }]}]
        elif isinstance(llm_request.input, list):
            messages = [msg.model_dump() if hasattr(msg, 'model_dump') else msg for msg in llm_request.input]
        else:
            raise ValueError("Invalid input format. Must be string or list of messages.")

        # Add files if any are provided (DeepInfra uses an OpenAI-compatible
        # chat completions endpoint, so we use standard vision content blocks).
        if llm_request.files:
            # Attach files to the first user message. If no user message exists yet,
            # create one at the front.
            target_index = 0
            found_user = False
            for idx, msg in enumerate(messages):
                if msg.get("role") == "user":
                    target_index = idx
                    found_user = True
                    break
            if not found_user:
                messages.insert(0, {"role": "user", "content": []})

            # Ensure content is a list.
            content = messages[target_index].get("content")
            if isinstance(content, str):
                messages[target_index]["content"] = [{"type": "text", "text": content}]
            elif not isinstance(content, list):
                messages[target_index]["content"] = []

            for file_data in llm_request.files:
                base64_uri = file_to_base64(file_data)
                if not base64_uri:
                    continue  # skip invalid files

                if base64_uri.startswith("data:image/"):
                    messages[target_index]["content"].append({
                        "type": "image_url",
                        "image_url": {"url": base64_uri}
                    })
                else:
                    # DeepInfra / most OpenAI-compatible providers only reliably support
                    # image inputs in the chat completions content array. Non-image files
                    # are best-effort: include them as a plain text note with the file name.
                    filename = _file_input_filename(file_data, default="file")
                    messages[target_index]["content"].append({
                        "type": "input_file",
                        "filename": filename,
                        "file_data": base64_uri
                    })
        # Build request payload and headers
        request_payload = {
            "model": llm_request.model,
            "messages": messages,
            # Has to set this default supported max_tokens value since it is an required input from deepinfra side; 
            # can be overridden below if provided in the request
            # Even if deepinfra supports documentation says it can handle up to 1000000 tokens, but when we tested above 16000 tokens it failed.
            "max_tokens": 16000,  
            "stream": llm_request.stream
        }
        request_headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }
        
        # TODO: If is_json_output is True, set the format to JSON Mode
        if llm_request.is_json_output:
            request_payload["response_format"] = "json"
            
        # TODO: If json_schema is provided, update the format to json_schema
        if llm_request.json_schema:
            request_payload["response_format"] = json.loads(llm_request.json_schema) if isinstance(llm_request.json_schema, str) else llm_request.json_schema
        
        # If max_output_tokens is provided and greater than 0 (in python 0 is falsy), include it in the payload
        if llm_request.max_output_tokens:
            request_payload["max_tokens"] = llm_request.max_output_tokens       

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
        
        # Get usage and finish_reason from DeepInfra response
        usage = response_data.get("usage", {})
        finish_reason = response_data.get("choices", [])[0].get("finish_reason", "")
        
        # Update llm_response with actual values
        llm_response.output = output
        llm_response.status = self._map_deepinfra_finish_reason_to_status(finish_reason)
        llm_response.finish_reason = self._map_deepinfra_finish_reason_to_finish_reason(finish_reason)
        llm_response.created_on = datetime.fromtimestamp(response_data.get("created", 0), tz=timezone.utc)
        llm_response.time_taken = round(end_time - start_time, 2)
        llm_response.input_tokens = usage.get("prompt_tokens", 0)
        llm_response.input_cached_tokens = 0 # DeepInfra does not provide cached tokens info
        llm_response.output_tokens = usage.get("completion_tokens", 0)
        llm_response.output_reasoning_tokens = 0 # DeepInfra does not provide reasoning tokens info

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
                credit_manager.post_credit_usage(task="deepinfra", request=credit_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted credit usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post credit usage data for request ID {llm_request.ref_id}. Error: {str(e)}")
                raise HTTPException(status_code=500, detail=f"Failed to post credit usage: {str(e)}")

        else:
            try:
                byok_usage_data = self._build_deepinfra_byok_usage(llm_request, llm_response, space_id, jwt)

                if not byok_usage_data:
                    logger.debug(f"No BYOK usage to post for request ID {llm_request.ref_id}.")
                    return llm_response

                byok_manager = ByokUsageManager()

                byok_manager.post_byok_usage(task="deepinfra", request=byok_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted BYOK usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post BYOK usage data for request ID {llm_request.ref_id}. Error: {str(e)}")

        # Return the final llm_response
        return llm_response

    def _build_deepinfra_byok_usage(self, llm_request: LLMRequest, llm_response: LLMResponse, space_id: str = None, jwt: str = None):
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

    # Helper: Map DeepInfra finish_reason to LLMResponse status
    def _map_deepinfra_finish_reason_to_status(self, finish_reason: str) -> str:
        mapping = {
            "stop": "completed",
            "length": "incomplete",
            "tool_calls": "tool_calls",
            "content_filter": "content_filter",
            "error": "failed",
            "cancelled": "cancelled"
        }
        
        # First try to get mapped status
        mapped_status = mapping.get(finish_reason)
        
        # Return mapped status if found
        if mapped_status:
            return mapped_status

        # Log the raw finish_reason if not mapped
        logger.debug(f"Raw DeepInfra finish_reason: {finish_reason}")
        return "unknown"

    # Helper: Map DeepInfra finish_reason to LLMResponse finish_reason compatible with OpenAI finish_reason
    def _map_deepinfra_finish_reason_to_finish_reason(self, finish_reason: str) -> str:
        mapping = {
            "length": "max_output_tokens",
        }
        
        return mapping.get(finish_reason, None)
