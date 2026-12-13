"""In-process LiteLLM speech synthesis for one LiveKit voice session.

Chat deltas are buffered into complete sentences so speech starts while the rest
of the answer is still streaming. The first segment also cuts at the earliest
clause boundary so audio starts before a long first sentence completes. A
sentence cut at the safe maximum keeps providers that never emit punctuation
speaking. LiveKit cancels this stream on interruption, which cancels the
in-flight provider call and the queued playback.
"""

from __future__ import annotations

import asyncio
import base64
import re
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Awaitable, Callable

from livekit import rtc
from livekit.agents import tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, APIConnectOptions
from livekit.agents.utils import codecs, shortuuid

from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.litellm.core.schemas import PronunciationEntry, TTSRequest, TTSResponse
from app.features.litellm.tts.litellm_tts_provider import LiteLLMTTSProvider

from .events import VoiceSessionEvents
from .metadata import VoiceJobClaims

SAMPLE_RATE = 24000
MAX_SENTENCE_CHARS = 200
FIRST_SEGMENT_MAX_CHARS = 80
FIRST_SEGMENT_MIN_CLAUSE_CHARS = 8

_SENTENCE_BOUNDARY = re.compile(r"[.!?…]+[\"'”’)\]]*\s+|[。！？｡]+")
_CLAUSE_BOUNDARY = re.compile(r"[,;:—–]\s+")
_SENTENCE_END = re.compile(r"(?<!\d)[.!?…]+[\"'”’)\]]*$")
_ABBREVIATIONS = frozenset(
    {"mr", "mrs", "ms", "dr", "prof", "st", "jr", "sr", "vs", "e.g", "i.e"}
)

SynthesizeSpeech = Callable[[TTSRequest, User], Awaitable[TTSResponse]]
StreamSynthesize = Callable[[TTSRequest, User], AsyncIterator[bytes]]


class SentenceBuffer:
    """Accumulate deltas and emit complete sentences in order."""

    def __init__(self, max_chars: int = MAX_SENTENCE_CHARS) -> None:
        self._max_chars = max_chars
        self._buffer = ""
        self._spoke_first = False

    def push(self, text: str) -> list[str]:
        self._buffer += text
        sentences: list[str] = []

        while True:
            limit = (
                min(FIRST_SEGMENT_MAX_CHARS, self._max_chars)
                if not self._spoke_first
                else self._max_chars
            )
            boundary = _sentence_boundary(self._buffer, at_end=not self._spoke_first)
            if not self._spoke_first:
                clause = _CLAUSE_BOUNDARY.search(self._buffer)
                if (
                    clause is not None
                    and len(self._buffer[: clause.end()].strip())
                    >= FIRST_SEGMENT_MIN_CLAUSE_CHARS
                    and (boundary is None or clause.start() < boundary.start())
                ):
                    boundary = clause

            if boundary and boundary.end() <= limit:
                sentence = self._buffer[: boundary.end()].strip()
                self._buffer = self._buffer[boundary.end() :]
                if sentence:
                    sentences.append(sentence)
                    self._spoke_first = True
                continue

            if len(self._buffer) >= limit:
                cut = self._buffer.rfind(" ", 0, limit)
                if cut > 0:
                    sentence = self._buffer[:cut].strip()
                    self._buffer = self._buffer[cut + 1 :]
                else:
                    sentence = self._buffer[:limit].strip()
                    self._buffer = self._buffer[limit :]
                if sentence:
                    sentences.append(sentence)
                    self._spoke_first = True
                continue

            return sentences

    def flush(self) -> list[str]:
        sentence = self._buffer.strip()
        self._buffer = ""
        self._spoke_first = False
        return [sentence] if sentence else []


def _sentence_boundary(text: str, *, at_end: bool) -> re.Match[str] | None:
    for match in _SENTENCE_BOUNDARY.finditer(text):
        if not _ends_abbreviation(text, match.start()):
            return match
    if at_end:
        match = _SENTENCE_END.search(text)
        if match is not None and not _ends_abbreviation(text, match.start()):
            return match
    return None


def _ends_abbreviation(text: str, start: int) -> bool:
    if text[start] != ".":
        return False
    words = text[:start].split()
    return bool(words) and words[-1].lstrip("(\"'“‘").lower() in _ABBREVIATIONS


def build_tts_request(claims: VoiceJobClaims, agent_settings: dict) -> TTSRequest:
    """Build the request template; each sentence only replaces its input."""

    tts_settings = agent_settings.get("tts") or {}
    voice_settings = agent_settings.get("ttsVoice") or {}
    agent_name = agent_settings.get("agentName") or ""
    speed = voice_settings.get("speed")
    pronunciations = [
        PronunciationEntry(term=entry["term"], pronunciation=entry["pronunciation"])
        for entry in agent_settings.get("pronunciations") or []
        if entry.get("term") and entry.get("pronunciation")
    ]

    return TTSRequest(
        provider=tts_settings.get("provider") or "",
        model=tts_settings.get("model") or "",
        input="",
        voice_id=voice_settings.get("voice") or None,
        speed=speed if speed is not None else 1.0,
        pronunciations=pronunciations or None,
        credential_name=tts_settings.get("credentialName") or None,
        ref_type="Agent",
        ref_id=str(claims.flow_id),
        ref_name=agent_name,
        action="AgentExecution",
    )


async def _decode_audio(output: str | None) -> list[rtc.AudioFrame]:
    """Decode the provider's base64 audio into mono 24 kHz PCM frames."""

    if not output:
        return []

    raw = base64.b64decode(output)
    decoder = codecs.AudioStreamDecoder(
        sample_rate=SAMPLE_RATE,
        num_channels=1,
        format="audio/wav" if raw[:4] == b"RIFF" else None,
    )
    try:
        decoder.push(raw)
        decoder.end_input()
        return [frame async for frame in decoder]
    finally:
        await decoder.aclose()


class LiteLLMTTS(tts.TTS):
    """Sentence-buffered TTS backed by the LiteLLM TTS provider."""

    def __init__(
        self,
        *,
        request: TTSRequest,
        user: User,
        synthesize_speech: SynthesizeSpeech | None = None,
        stream_synthesize: StreamSynthesize | None = None,
        events: VoiceSessionEvents | None = None,
    ) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=True),
            sample_rate=SAMPLE_RATE,
            num_channels=1,
        )
        self._request = request
        self._user = user
        self._synthesize_speech = synthesize_speech or LiteLLMTTSProvider().synthesize
        self._stream_synthesize = stream_synthesize
        self._session_events = events

    @property
    def model(self) -> str:
        return self._request.model

    @property
    def provider(self) -> str:
        return self._request.provider

    def synthesize(
        self,
        text: str,
        *,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> tts.ChunkedStream:
        return self._synthesize_with_stream(text, conn_options=conn_options)

    def stream(
        self,
        *,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> tts.SynthesizeStream:
        return LiteLLMTTSSynthesizeStream(
            tts_instance=self,
            conn_options=conn_options,
            events=self._session_events,
            turn_id=self._session_events.current_turn_id()
            if self._session_events is not None
            else None,
        )

    async def _synthesize_sentence(self, sentence: str) -> list[rtc.AudioFrame]:
        if not sentence.strip():
            return []
        request = self._request.model_copy(update={"input": sentence})
        response = await self._synthesize_speech(request, self._user)
        return await _decode_audio(response.output)


class LiteLLMTTSSynthesizeStream(tts.SynthesizeStream):
    """Speak each buffered sentence as soon as it is complete."""

    def __init__(
        self,
        *,
        tts_instance: LiteLLMTTS,
        conn_options: APIConnectOptions,
        events: VoiceSessionEvents | None,
        turn_id: int | None,
    ) -> None:
        super().__init__(tts=tts_instance, conn_options=conn_options)
        self._adapter = tts_instance
        self._sentences = SentenceBuffer()
        self._session_events = events
        self._turn_id = turn_id
        self._first_audio_sent = False

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        output_emitter.initialize(
            request_id=shortuuid(),
            sample_rate=self._adapter.sample_rate,
            num_channels=self._adapter.num_channels,
            mime_type="audio/pcm",
        )

        async for chunk in self._input_ch:
            if isinstance(chunk, tts.SynthesizeStream._FlushSentinel):
                await self._speak(output_emitter, self._sentences.flush())
                continue
            await self._speak(output_emitter, self._sentences.push(chunk))

        await self._speak(output_emitter, self._sentences.flush())

    async def _speak(self, output_emitter: tts.AudioEmitter, sentences: list[str]) -> None:
        for sentence in sentences:
            if not sentence.strip():
                continue
            started_at = time.perf_counter()
            if self._adapter._stream_synthesize is not None:
                if await self._speak_streaming(output_emitter, sentence, started_at):
                    continue
            await self._speak_sentence(output_emitter, sentence, started_at)

    async def _speak_sentence(
        self,
        output_emitter: tts.AudioEmitter,
        sentence: str,
        started_at: float,
    ) -> None:
        try:
            frames = await self._adapter._synthesize_sentence(sentence)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "[voice-agent] speech synthesis failed: %s",
                type(error).__name__,
            )
            return
        if frames and self._session_events is not None:
            self._session_events.tts_synthesis_started(self._turn_id, at=started_at)
            self._session_events.tts_first_frame(self._turn_id)
            self._session_events.tts_path(self._turn_id, streamed=False)
        for frame in frames:
            output_emitter.push_frame(frame)
            if not self._first_audio_sent and self._session_events is not None:
                self._first_audio_sent = True
                self._session_events.tts_first_audio(self._turn_id)

    async def _speak_streaming(
        self,
        output_emitter: tts.AudioEmitter,
        sentence: str,
        started_at: float,
    ) -> bool:
        # IMPORTANT NOTE: False retries the sentence via non-streaming; True
        # stops without replay once audio already started.
        if self._session_events is not None:
            self._session_events.tts_synthesis_started(self._turn_id, at=started_at)
        request = self._adapter._request.model_copy(update={"input": sentence})
        pending = bytearray()
        emitted = False
        try:
            stream = self._adapter._stream_synthesize(request, self._adapter._user)
            async with aclosing(stream):
                async for chunk in stream:
                    pending.extend(chunk)
                    while len(pending) >= 2:
                        take = min(len(pending) - len(pending) % 2, 1920)
                        if take == 0:
                            break
                        frame = rtc.AudioFrame(
                            data=pending[:take],
                            sample_rate=SAMPLE_RATE,
                            num_channels=1,
                            samples_per_channel=take // 2,
                        )
                        del pending[:take]
                        if not emitted:
                            emitted = True
                            if self._session_events is not None:
                                self._session_events.tts_first_frame(self._turn_id)
                                self._session_events.tts_path(self._turn_id, streamed=True)
                        output_emitter.push_frame(frame)
                        if not self._first_audio_sent and self._session_events is not None:
                            self._first_audio_sent = True
                            self._session_events.tts_first_audio(self._turn_id)
            if pending:
                pending.clear()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if not emitted:
                logger.warning(
                    "[voice-agent] streaming speech synthesis failed: %s",
                    type(error).__name__,
                )
                return False
            logger.warning(
                "[voice-agent] streaming speech synthesis stopped: %s",
                type(error).__name__,
            )
            return True
        if not emitted:
            logger.warning("[voice-agent] streaming speech synthesis produced no audio")
        return emitted
