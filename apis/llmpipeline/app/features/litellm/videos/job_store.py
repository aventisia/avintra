# In-memory video job records scoped to the calling tenant and user.
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

_JOB_TTL_SECONDS = 24 * 3600


@dataclass
class VideoJob:
    job_id: str
    tenant_id: str
    user_id: str
    provider: str
    model: str
    credential_name: str | None = None
    provider_job_id: str | None = None
    stage: str = "queued"
    progress: float | None = None
    error: str | None = None
    file_url: str | None = None
    mime_type: str = "video/mp4"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)


_jobs: dict[str, VideoJob] = {}


def create_job(tenant_id: str, user_id: str, provider: str, model: str, credential_name: str | None = None) -> VideoJob:
    job = VideoJob(job_id=uuid.uuid4().hex, tenant_id=tenant_id, user_id=user_id, provider=provider, model=model, credential_name=credential_name)
    _jobs[job.job_id] = job
    _sweep()
    return job


def get_job(job_id: str, tenant_id: str, user_id: str) -> VideoJob | None:
    _sweep()
    job = _jobs.get(job_id)
    if not job:
        return None
    if job.tenant_id != tenant_id or job.user_id != user_id:
        return None
    return job


def update_job(job_id: str, tenant_id: str, user_id: str, **fields: object) -> VideoJob | None:
    job = _jobs.get(job_id)
    if not job:
        return None
    if job.tenant_id != tenant_id or job.user_id != user_id:
        return None
    for key, value in fields.items():
        setattr(job, key, value)
    job.updated_at = time.time()
    return job


def _sweep() -> None:
    now = time.time()
    expired = [job_id for job_id, job in _jobs.items() if now - job.updated_at > _JOB_TTL_SECONDS]
    for job_id in expired:
        del _jobs[job_id]
