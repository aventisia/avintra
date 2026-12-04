"""AI detection for recorded speech windows.

The call only records text windows and their playout times. Detection runs in a
background task, and the resulting character ranges are mapped back to audio
timestamps for post-call muting. Audio itself is never sent to a model.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from app.core.config import settings
from app.core.logger import logger
from app.features.redaction import RedactionPolicy
from app.features.redaction.ai_detector import (
    AiPiiDetector,
    call_detector_with_retries,
)
from app.features.redaction.policy import find_redaction_spans

from .metadata import VoiceJobClaims
from .recording_redaction import RecordingSegment
from .stt_adapter import build_user

SPEAKING_RATE_CHARS_PER_SECOND = 15.0
RECORDING_MUTE_MARGIN_SECONDS = 0.15
MIN_MUTE_SECONDS = 0.25
MIN_SPEAKING_WINDOW_SECONDS = 1.0
MIN_SPEECH_DURATION_SECONDS = 0.2
# shortcut: 256 windows is hours of speech; revisit if a single call can queue more.
MAX_PENDING_WINDOWS = 256

_FAILED_SEGMENT = RecordingSegment(start_s=-1.0, end_s=-1.0)


@dataclass(frozen=True)
class RecordingWindow:
    """One spoken text window with times relative to the recording start."""

    start_s: float
    end_s: float
    text: str


class RecordingRedactionBatcher:
    """Detect configured PII in speech windows without blocking the call."""

    def __init__(
        self,
        claims: VoiceJobClaims,
        agent_settings: dict,
        policy: RedactionPolicy,
    ) -> None:
        if policy.ai is None or not policy.recording_categories:
            raise ValueError("AI recording redaction requires a configured model")

        self._claims = claims
        self._detector = AiPiiDetector(
            policy.ai,
            build_user(claims),
            categories=policy.recording_categories,
            mode=policy.mode,
            ref_id=str(claims.flow_id),
            ref_name=str(agent_settings.get("agentName") or ""),
        )
        self._queue: asyncio.Queue[RecordingWindow | None] = asyncio.Queue(
            maxsize=MAX_PENDING_WINDOWS
        )
        self._segments: list[RecordingSegment] = []
        self._failed = False
        self._closing = False
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    def add_window(self, start_s: float, end_s: float, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        # IMPORTANT NOTE: a window queued after the close sentinel is never
        # detected, so treat it as detection failure and fail the recording closed.
        if self._closing:
            self._failed = True
            return
        if end_s <= start_s:
            end_s = start_s + max(
                MIN_SPEAKING_WINDOW_SECONDS,
                len(text) / SPEAKING_RATE_CHARS_PER_SECOND,
            )
        try:
            self._queue.put_nowait(RecordingWindow(start_s, end_s, text))
        except asyncio.QueueFull:
            # IMPORTANT NOTE: a full queue means detection is far behind the call;
            # fail the recording closed rather than drop windows and ship raw audio.
            self._failed = True

    async def aclose(self, *, flush: bool = True) -> list[RecordingSegment]:
        """Stop detection and return the mute segments found so far."""

        self._closing = True
        if not flush:
            # IMPORTANT NOTE: a partial pass cannot be trusted to have seen
            # every window, so an abandoned close marks the recording failed.
            self._failed = True
        task = self._task
        if task is not None:
            cancelled = False
            try:
                self._queue.put_nowait(None)
            except asyncio.QueueFull:
                self._failed = True
                task.cancel()
                cancelled = True
            if cancelled or not flush:
                if not cancelled:
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            else:
                await task
            self._task = None
        return self._result()

    def _result(self) -> list[RecordingSegment]:
        segments = list(self._segments)
        if self._failed:
            segments.append(_FAILED_SEGMENT)
        return segments

    # IMPORTANT NOTE: one failed model call must fail the recording closed rather
    # than leave raw audio downloadable.
    async def _run(self) -> None:
        while True:
            window = await self._queue.get()
            if window is None:
                self._queue.task_done()
                return

            batch = [window]
            stop = False
            while len(batch) < max(1, settings.VOICE_PII_BATCH_MAX_MESSAGES):
                try:
                    next_window = self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                if next_window is None:
                    self._queue.task_done()
                    stop = True
                    break
                batch.append(next_window)
                if (
                    sum(len(item.text) for item in batch)
                    >= max(1, settings.VOICE_PII_BATCH_MAX_CHARS)
                ):
                    break

            try:
                await self._process(batch, flush=self._closing)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                self._failed = True
                logger.warning(
                    "[voice-agent] recording AI redaction failed conversation=%s error=%s",
                    self._claims.conversation_id,
                    type(error).__name__,
                )
            finally:
                for _ in batch:
                    self._queue.task_done()

            if stop:
                return

    async def _process(
        self, batch: list[RecordingWindow], *, flush: bool = False
    ) -> None:
        values = await self._detect_with_retries(
            [window.text for window in batch], flush=flush
        )
        if values is None:
            self._failed = True
            return
        for window, window_values in zip(batch, values):
            for span in find_redaction_spans(window.text, window_values):
                self._segments.append(
                    _segment_for_span(window, span.start, span.end)
                )

    async def _detect_with_retries(
        self, texts: list[str], *, flush: bool = False
    ) -> list[tuple[tuple[str, str], ...]] | None:
        return await call_detector_with_retries(
            lambda: self._detector.detect(texts),
            flush=flush,
            conversation_id=self._claims.conversation_id,
            label="recording AI redaction failed",
        )


def _segment_for_span(
    window: RecordingWindow,
    start: int,
    end: int,
) -> RecordingSegment:
    duration = max(MIN_SPEECH_DURATION_SECONDS, window.end_s - window.start_s)
    text_length = max(1, len(window.text))
    span_start = window.start_s + duration * (start / text_length)
    span_end = window.start_s + duration * (end / text_length)
    # IMPORTANT NOTE: text position only estimates playout time; a small margin
    # keeps the edge of a spoken value inside the muted range.
    start_s = max(0.0, span_start - RECORDING_MUTE_MARGIN_SECONDS)
    end_s = max(
        start_s + MIN_MUTE_SECONDS,
        span_end + RECORDING_MUTE_MARGIN_SECONDS,
    )
    return RecordingSegment(start_s=start_s, end_s=end_s)
