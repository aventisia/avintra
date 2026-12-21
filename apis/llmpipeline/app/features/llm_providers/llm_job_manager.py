import uuid
from typing import AsyncGenerator, Callable, Dict
from app.features.auth.authenticated_user import User
from app.features.llm_providers.llm_providers_schemas import LLMRequest

# In-memory job tracking. The stored factory is never called by the manager;
# removing the job_id is the cancellation signal checked by the stream.
active_llm_jobs: Dict[str, Callable[[], AsyncGenerator[str, None]]] = {}
job_owners: Dict[str, str] = {}

# Start a streaming LLM job and return job_id and generator
async def start_llm_streaming_job(llm_provider, llm_request: LLMRequest, user: User):
    job_id = str(uuid.uuid4())
    
    # Define the event stream generator
    async def event_stream():
        try:
            async for chunk in llm_provider.stream_llm_response(llm_request, job_id, user):
                # If job is cancelled, stop streaming
                if job_id not in active_llm_jobs:
                    break
                yield chunk
        finally:
            # Cleanup job when finished or cancelled
            active_llm_jobs.pop(job_id, None)
            job_owners.pop(job_id, None)

    # Register the generator for cancellation tracking
    active_llm_jobs[job_id] = event_stream
    job_owners[job_id] = str(user.user_id)
    return job_id, event_stream

# Cancel a running job by job_id
def cancel_llm_job(job_id: str, owner_id: str):
    if job_owners.get(job_id) != owner_id:
        return False
    job_owners.pop(job_id, None)
    return active_llm_jobs.pop(job_id, None) is not None

# Utility to get active jobs
def get_active_llm_jobs(owner_id: str):
    return [job_id for job_id in active_llm_jobs if job_owners.get(job_id) == owner_id]
