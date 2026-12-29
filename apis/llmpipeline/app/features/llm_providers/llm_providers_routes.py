# API routes for LLM Providers
import time
from datetime import datetime, timezone

from app.dependencies.authorize import authorize
from app.features.auth.authenticated_user import User
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from app.utils.errors import friendly_error, redact_secrets
from .llm_providers_schemas import EmbeddingRequest, LLMRequest, LLMResponse
from .provider_dispatcher import get_provider_for_request
from .llm_kb_retrieval import retrieve_and_inject_kb_context
from .llm_skill_retrieval import resolve_and_inject_skill_context
from app.features.llm_providers.llm_job_manager import start_llm_streaming_job, cancel_llm_job, get_active_llm_jobs
from app.core.logger import log_exception, logger

router = APIRouter()


def _record_usage_once(
    llm_request: LLMRequest,
    response: LLMResponse,
    user: User,
) -> None:
    from app.features.langgraph.services.credit_usage_service import credit_usage_service
    from app.features.litellm.core.credit_utils import agent_has_fixed_credits
    from app.features.litellm.core.credentials import is_byok

    if is_byok(llm_request.credential_name):
        credit_usage_service.post_byok_usage(
            request=llm_request,
            response=response,
            jwt=user.access_token,
            space_id=user.space_id,
        )
    elif not agent_has_fixed_credits(llm_request.ref_id, user.access_token):
        credit_usage_service.post_usage(
            request=llm_request,
            response=response,
            jwt=user.access_token,
            space_id=user.space_id,
        )


async def _generate_text_ai_tools_response(
    llm_request: LLMRequest,
    user: User,
) -> LLMResponse:
    from app.features.langgraph.services.text_ai_tool_runner import (
        TextAIToolRunError,
        run_text_ai_tools,
    )

    start = time.perf_counter()
    try:
        result = await run_text_ai_tools(llm_request, user)
    except TextAIToolRunError as e:
        partial = e.partial_result
        response = LLMResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output="",
            tools=partial.tools or None,
            status="failed",
            finish_reason="error",
            created_on=datetime.now(timezone.utc),
            max_output_tokens=llm_request.max_output_tokens,
            stream=False,
            time_taken=partial.time_taken,
            input_tokens=partial.input_tokens,
            input_cached_tokens=partial.input_cached_tokens,
            cache_write_tokens=partial.cache_write_tokens,
            output_tokens=partial.output_tokens,
            output_reasoning_tokens=partial.output_reasoning_tokens,
            is_json_output=llm_request.is_json_output,
            credential_name=llm_request.credential_name,
            error=redact_secrets(friendly_error(e.cause)),
        )
        if partial.has_usage:
            _record_usage_once(llm_request, response, user)
        if isinstance(e.cause, HTTPException):
            raise e.cause
        log_exception(logger, e.cause, "Text AI tool request error: ")
        return response
    except HTTPException:
        raise
    except Exception as e:
        log_exception(logger, e, "Text AI tool request error: ")
        return LLMResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output="",
            status="failed",
            finish_reason="error",
            created_on=datetime.now(timezone.utc),
            max_output_tokens=llm_request.max_output_tokens,
            stream=False,
            time_taken=round(time.perf_counter() - start, 2),
            is_json_output=llm_request.is_json_output,
            credential_name=llm_request.credential_name,
            error=redact_secrets(friendly_error(e)),
        )
    response = LLMResponse(
        provider=llm_request.provider,
        model=llm_request.model,
        output=result.output,
        tools=result.tools,
        status=result.status,
        finish_reason=result.finish_reason,
        created_on=datetime.now(timezone.utc),
        max_output_tokens=llm_request.max_output_tokens,
        stream=False,
        time_taken=result.time_taken,
        input_tokens=result.input_tokens,
        input_cached_tokens=result.input_cached_tokens,
        cache_write_tokens=result.cache_write_tokens,
        output_tokens=result.output_tokens,
        output_reasoning_tokens=result.output_reasoning_tokens,
        is_json_output=llm_request.is_json_output,
        credential_name=llm_request.credential_name,
    )
    _record_usage_once(llm_request, response, user)
    return response

# Generate LLM response (streaming or non-streaming)
@router.post('/llm/generate')
async def generate_llm_response_route(llm_request: LLMRequest, _user: User = Depends(authorize())):
    try:
        # Normalize credential_name:
        # - Convert to string and trim surrounding whitespace.
        # - Treat None, empty strings, and whitespace-only values as "no credential".
        credential_name = (
            str(llm_request.credential_name).strip()
            if llm_request.credential_name is not None
            else ""
        )

        # Empty or whitespace-only value means no credential was provided.
        if not credential_name:
            llm_request.credential_name = None
        else:
            # Preserve the normalized credential name.
            llm_request.credential_name = credential_name

        llm_provider = get_provider_for_request(llm_request.provider, llm_request.credential_name)

        # Retrieve KB context chunks and inject into input if kb_names are provided
        if llm_request.kb_names:
            await retrieve_and_inject_kb_context(
                llm_request,
                _user,
                notify_failure=bool(llm_request.is_chat_agent or llm_request.is_voice_agent),
            )

        # Resolve selected skills and inject skill instructions into input if skill_names are provided
        if llm_request.skill_names:
            await resolve_and_inject_skill_context(llm_request, _user)

        if (
            not llm_request.stream
            and not llm_request.is_chat_agent
            and not llm_request.is_voice_agent
            and llm_request.tool_config
        ):
            from app.features.langgraph.services.text_ai_tool_runner import (
                supports_text_ai_tools,
            )

            if supports_text_ai_tools(llm_request.provider):
                return await _generate_text_ai_tools_response(llm_request, _user)

        # Send request to provider and return response (streaming or non-streaming)
        if llm_request.stream:
            job_id, event_stream = await start_llm_streaming_job(llm_provider, llm_request, _user)
            # Use StreamingResponse for streaming
            return StreamingResponse(
                event_stream(),
                media_type="text/event-stream",
                headers={
                    "X-Job-Id": job_id,
                    "X-Accel-Buffering": "no",
                    "Cache-Control": "no-cache",
                },
            )
        else:
            # Use await for non-streaming
            return await llm_provider.generate_llm_response(llm_request, _user)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating LLM response: {e}")
        raise HTTPException(status_code=500, detail="Error generating LLM response.")
    
# Cancel a running llm job
@router.post('/llm/cancel/{job_id}')
async def cancel_llm_job_route(job_id: str, _user: User = Depends(authorize())):
    success = cancel_llm_job(job_id, str(_user.user_id))
    return {"job_id": job_id, "status": "cancelled" if success else "not_found"}

# Get all active llm jobs
@router.get('/llm/active-jobs')
async def list_active_jobs_route(_user: User = Depends(authorize())):
    return {"active_jobs": get_active_llm_jobs(str(_user.user_id))}

# Generate embeddings
@router.post('/llm/embeddings')
async def generate_embedding_route(
    embedding_request: EmbeddingRequest,
    _user: User = Depends(authorize())
):
    try:
        # Normalize credential_name:
        # - Convert to string and trim surrounding whitespace.
        # - Treat None, empty strings, and whitespace-only values as "no credential".
        credential_name = (
            str(embedding_request.credential_name).strip()
            if embedding_request.credential_name is not None
            else ""
        )

        # Empty or whitespace-only value means no credential was provided.
        if not credential_name:
            embedding_request.credential_name = None
        else:
            # Preserve the normalized credential name.
            embedding_request.credential_name = credential_name

        embedding_provider = get_provider_for_request(
            embedding_request.provider, embedding_request.credential_name
        )

        # Call provider to generate embeddings
        return await embedding_provider.generate_embeddings(
            embedding_request,
            _user
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating embeddings: {e}")
        raise HTTPException(status_code=500, detail="Error generating embeddings.")
