"""The turn a Create click starts: what the model sees, what it may call, and what gets billed."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
from langchain_core.messages import AIMessageChunk, HumanMessage

from app.core.byok_usage_manager import ByokUsageManager
from app.core.credit_manager import CreditManagerService
from app.features.auth.authenticated_user import User
from app.features.langgraph.services import automation_build_ee as build
from app.features.langgraph.services.credit_usage_service import CreditUsageService
from app.features.llm_providers.llm_providers_schemas import LLMRequest, LLMResponse

BLUEPRINT = '{"type":"automation","title":"Daily check","steps":[{"title":"Wait","detail":"5 seconds"}]}'
CREATED = {"automationId": "a-1", "name": "Daily check", "stillToSetUp": []}


def _request(**extra) -> LLMRequest:
    return LLMRequest(
        provider="anthropic",
        model="claude-sonnet-5-5",
        input=[{"role": "user", "content": "Create this automation: Daily check. My password is hunter2"}],
        conversation_id=str(uuid4()),
        action="LandingChat",
        build_key="k" * 64,
        build_blueprint=BLUEPRINT,
        **extra,
    )


def _user() -> User:
    return User(
        user_id=uuid4(), username="u", roles=["TD"], tenant_id=uuid4(), access_token="t", space_id="s-1"
    )


def _calls(name: str, args: dict, call_id: str = "c1") -> AIMessageChunk:
    return AIMessageChunk(
        content="",
        tool_call_chunks=[{"name": name, "args": json.dumps(args), "id": call_id, "index": 0}],
    )


class _Model:
    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []
        self.tools = []

    def bind_tools(self, tools):
        self.tools = [tool["function"]["name"] for tool in tools]
        return self

    async def astream(self, messages):
        self.seen.append(list(messages))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        for start in range(0, len(reply.content), 4):
            yield AIMessageChunk(content=reply.content[start : start + 4])
        yield reply.model_copy(update={"content": ""})


def _run(replies, handler, request=None, sandbox=True, user=None):
    model = _Model(replies)
    posted: list[httpx.Request] = []
    billed: list[LLMRequest] = []

    def respond(sent: httpx.Request) -> httpx.Response:
        posted.append(sent)
        if sent.url.path.endswith("/steps"):
            return httpx.Response(200, json={"data": []})
        return handler(sent)

    client = httpx.AsyncClient
    conversations = MagicMock()
    conversations.ensure_conversation_access = AsyncMock()
    conversations.get_conversation_owner = AsyncMock(return_value=("t", "u"))
    conversations.truncate_history = AsyncMock()
    conversations.save_message = AsyncMock()
    conversations.save_transcript = AsyncMock()
    conversations.build_request_messages = lambda _: [HumanMessage(content="Create this automation")]
    request = request or _request()

    async def collect():
        return [frame async for frame in build.stream_automation_build(request, user or _user())]

    session = MagicMock()
    session.return_value.__aenter__ = AsyncMock(return_value=AsyncMock())
    session.return_value.__aexit__ = AsyncMock(return_value=False)
    with (
        patch.object(build, "get_db_session_context", session),
        patch.object(build, "create_chat_model", lambda *_, **__: model),
        patch.object(build, "is_community_deployment", lambda: False),
        patch.object(build.settings, "SANDBOX_ENABLED", sandbox),
        patch.object(build.httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)),
        patch.object(build.chat_service, "conversation_service", conversations),
        patch.object(build.chat_service, "forget_thread", AsyncMock()),
        patch.object(
            build.chat_service,
            "_create_final_response",
            lambda **kw: billed.append(kw["request"]),
        ),
    ):
        frames = asyncio.run(collect())
    return frames, model, posted, billed, conversations


def test_create_uses_the_servers_key_and_only_the_blueprint():
    plan = {"name": "Daily check", "steps": [], "buildKey": "chosen-by-model", "trigger": {"type": "schedule"}}

    frames, model, posted, billed, conversations = _run(
        [_calls("create_automation", plan)], lambda _: httpx.Response(201, json={"data": CREATED})
    )

    sent = json.loads(posted[-1].content)
    assert sent["buildKey"] == "k" * 64 and "trigger" not in sent
    assert posted[-1].headers["x-space-id"] == "s-1"
    assert model.tools == ["search_automation_actions", "get_automation_action", "create_automation"]
    assert "hunter2" not in "".join(str(message.content) for message in model.seen[0])
    assert [frame.type for frame in frames] == ["tool_call", "tool_call", "delta", "done"]
    result = json.loads(frames[1].output["content"])
    assert result["trigger"] == {"type": "schedule"} and frames[1].output["status"] == "success"
    assert "isn't published" in frames[-1].output
    assert [(usage.action, usage.ref_type) for usage in billed] == [("AgentBuilding", "Platform")]
    assert conversations.save_transcript.await_count == 1


def test_a_refused_plan_goes_back_to_the_model_and_every_call_is_billed():
    answers = [httpx.Response(400, text="Step 'A': nothing produces {{x}}."), httpx.Response(201, json={"data": CREATED})]

    frames, model, _, billed, _ = _run(
        [_calls("create_automation", {"name": "n", "steps": []}), _calls("create_automation", {"name": "n", "steps": []}, "c2")],
        lambda _: answers.pop(0),
    )

    assert frames[1].output["status"] == "error"
    assert "nothing produces" in model.seen[1][-1].content
    assert len(billed) == 2 and frames[-1].type == "done"


def test_a_plan_refused_three_times_creates_nothing_and_says_why():
    frames, model, _, _, _ = _run(
        [_calls("create_automation", {"name": "n", "steps": []})],
        lambda _: httpx.Response(400, text="No such step."),
    )

    assert len(model.seen) == build.MAX_REFUSED_PLANS
    assert frames[-2].type == "error" and "nothing was created" in frames[-2].output


def test_a_refused_person_stops_the_build():
    frames, model, _, _, _ = _run(
        [_calls("create_automation", {"name": "n", "steps": []})],
        lambda _: httpx.Response(403, text="Only Tenant Developers can create automations."),
    )

    assert len(model.seen) == 1
    assert frames[-2].output == "Only Tenant Developers can create automations."


def test_without_the_sandbox_nothing_is_called():
    frames, model, posted, billed, _ = _run([_calls("create_automation", {})], None, sandbox=False)

    assert [frame.type for frame in frames] == ["error", "done"]
    assert not model.seen and not posted and not billed


def test_a_streamed_answer_is_saved_as_it_was_said():
    frames, _, _, _, conversations = _run([AIMessageChunk(content="That step cannot be built.")], None)

    assert frames[-1].output == "That step cannot be built."
    assert conversations.save_transcript.await_args.kwargs["content"] == "That step cannot be built."


def test_another_model_or_role_starts_nothing():
    for extra in (
        {"request": _request().model_copy(update={"model": "claude-haiku-5-5"})},
        {"user": _user().model_copy(update={"roles": ["TU"]})},
    ):
        frames, model, posted, _, _ = _run([_calls("create_automation", {})], None, **extra)

        assert [frame.type for frame in frames] == ["error", "done"]
        assert not model.seen and not posted


def test_a_second_click_while_building_starts_no_second_build():
    build._building.add("k" * 64)
    try:
        frames, model, posted, billed, conversations = _run([_calls("create_automation", {})], None)
        assert not conversations.save_message.await_count
    finally:
        build._building.discard("k" * 64)

    assert "still being built" in frames[-1].output
    assert not model.seen and not posted and not billed


def test_a_disconnect_does_not_stop_the_build():
    async def scenario():
        finished = asyncio.Event()

        async def slow_build(*_):
            yield build._frame(_request(), "delta", "one")
            await asyncio.sleep(0.01)
            finished.set()

        session = MagicMock()
        session.return_value.__aenter__ = AsyncMock()
        session.return_value.__aexit__ = AsyncMock(return_value=False)
        with patch.object(build, "build_turn", slow_build), patch.object(build, "get_db_session_context", session):
            stream = build.stream_automation_build(_request(), _user())
            await anext(stream)
            await stream.aclose()
            await asyncio.wait_for(finished.wait(), 1)

    asyncio.run(scenario())


def test_build_usage_keeps_its_name_and_bills_a_model_accounts_has_no_name_for():
    assert CreditManagerService()._sanitize_action("AgentBuilding") == "AgentBuilding"
    assert ByokUsageManager()._sanitize_action("AgentBuilding") == "AgentBuilding"

    service = CreditUsageService()
    usage = LLMResponse(provider="openai", model="gpt-5.6-terra", output="", input_tokens=10, output_tokens=5)
    request = _request().model_copy(update={"provider": "openai", "model": "gpt-5.6-terra", "action": "AgentBuilding"})
    with patch.object(service._credit_manager, "post_credit_usage") as post:
        service.post_usage(request, usage, jwt="t")

    assert [entry["ServiceType"] for entry in post.call_args.kwargs["request"]] == [
        "CustomInputService",
        "CustomOutputService",
    ]
