"""A hold that cuts off a reply, on a real LiveKit session with fake model and speaker."""

import asyncio
import time

from livekit import rtc
from livekit.agents import Agent, AgentSession, llm
from livekit.agents.voice import io
from livekit.agents.voice.transcription import TranscriptSynchronizer

from voice_agent.call_control import CallController

REPLY = "Here is the policy wording for your account. " * 8


class _Speaker(io.AudioOutput):
    def __init__(self):
        super().__init__(
            label="speaker", capabilities=io.AudioOutputCapabilities(pause=False)
        )
        self.pushed = 0.0
        self.started = 0.0

    async def capture_frame(self, frame):
        await super().capture_frame(frame)
        if not self.pushed:
            self.started = time.time()
            self.on_playback_started(created_at=self.started)
        self.pushed += frame.duration

    def flush(self):
        super().flush()

    def clear_buffer(self):
        if self.pushed:
            position = min(self.pushed, time.time() - self.started)
            self.pushed = 0.0
            self.on_playback_finished(playback_position=position, interrupted=True)


class _Captions(io.TextOutput):
    def __init__(self):
        super().__init__(label="captions", next_in_chain=None)

    async def capture_text(self, text):
        pass

    def flush(self):
        pass


class _Model(llm.RealtimeModel):
    def __init__(self):
        super().__init__(
            capabilities=llm.RealtimeCapabilities(
                message_truncation=True,
                turn_detection=True,
                user_transcription=True,
                auto_tool_reply_generation=False,
                audio_output=True,
                manual_function_calls=False,
            )
        )

    def session(self, **_):
        self.current = _ModelSession(self)
        return self.current

    async def aclose(self):
        pass


class _ModelSession(llm.RealtimeSession):
    def __init__(self, model):
        super().__init__(model)
        self._context = llm.ChatContext.empty()

    chat_ctx = property(lambda self: self._context)
    tools = property(lambda self: llm.ToolContext.empty())

    async def update_instructions(self, instructions):
        pass

    async def update_chat_ctx(self, chat_ctx):
        self._context = chat_ctx.copy()

    async def update_tools(self, tools):
        pass

    def update_options(self, **_):
        pass

    def push_audio(self, frame):
        pass

    def push_video(self, frame):
        pass

    def generate_reply(self, **_):
        return asyncio.get_running_loop().create_future()

    def commit_audio(self):
        pass

    def clear_audio(self):
        pass

    def interrupt(self):
        pass

    def truncate(self, **_):
        pass

    async def aclose(self):
        pass


def _reply(model_session):
    async def text():
        yield REPLY

    async def audio():
        for _ in range(200):
            yield rtc.AudioFrame(b"\0\0" * 2400, 24000, 1, 2400)

    async def messages():
        modalities = asyncio.get_running_loop().create_future()
        modalities.set_result(["audio", "text"])
        yield llm.MessageGeneration(
            message_id="reply",
            text_stream=text(),
            audio_stream=audio(),
            modalities=modalities,
        )

    async def functions():
        return
        yield

    model_session.emit(
        "generation_created",
        llm.GenerationCreatedEvent(
            message_stream=messages(),
            function_stream=functions(),
            user_initiated=False,
            response_id="response",
        ),
    )


def test_a_hold_reports_only_the_words_that_played():
    async def run():
        model = _Model()
        agent_session = AgentSession(llm=model, vad=None)
        synchronizer = TranscriptSynchronizer(
            next_in_chain_audio=_Speaker(), next_in_chain_text=_Captions()
        )
        agent_session.output.audio = synchronizer.audio_output
        agent_session.output.transcription = synchronizer.text_output
        items = []
        agent_session.on(
            "conversation_item_added", lambda event: items.append(event.item)
        )
        controller = CallController(
            set_audio_enabled=agent_session.output.set_audio_enabled,
            interrupt_agent=lambda: agent_session.interrupt(force=True),
        )
        await agent_session.start(agent=Agent(instructions=""), record=False)
        try:
            _reply(model.current)
            await asyncio.sleep(1.5)
            assert controller.start_hold(None) is True
            await asyncio.sleep(0.5)
            assert agent_session.output.audio_enabled is False
        finally:
            controller.cancel()
            await agent_session.aclose()
        return items, controller

    items, controller = asyncio.run(run())

    items = [item for item in items if item.type == "message"]
    assert len(items) == 1
    assert 0 < len(items[0].text_content) < len(REPLY) / 2
    assert items[0].created_at < controller.silenced_since
