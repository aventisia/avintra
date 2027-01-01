"""Execute one configured tool call for any engine.

The LangGraph tool node and the realtime voice bridge both run tools through
this module, so a call has one implementation for LangChain tools, Corsair,
Outlook, custom OpenAPI tools, and credential lookup.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime

from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.tools.m365 import (
    M365_TOOLS,
    M365ToolError,
    execute_m365_tool_call,
    split_m365_tool_name,
)
from app.features.langgraph.tools.outlook.outlook_client import send_email_via_outlook
from app.features.langgraph.tools.queues import QUEUE_TOOLS
from app.features.langgraph.tools.queues.queues_client import (
    QUEUES_TOOL_ROOT,
    QueueToolError,
    execute_queue_tool_call,
    is_queue_tool_name,
    require_queue_tool_action,
)
from app.features.langgraph.tools.sandbox.attachment_staging_ee import attachments_in
from app.features.langgraph.tools.sandbox.automation_ee import (
    SAVE_AUTOMATION_TOOL_NAME,
    save_automation_call,
)
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import (
    home_chat_sandbox_offered,
    RUN_PYTHON_TOOL_NAME,
    run_python_call,
    save_connector_result,
)
from app.features.langgraph.tools.sandbox.skill_script_tool_ee import (
    RUN_SKILL_SCRIPT_TOOL_NAME,
    run_skill_script_call,
    skill_files_for_run_python,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest, ToolConfig
from app.features.llm_providers.services.corsair_sidecar_service import (
    CorsairSidecarServiceError,
    invoke_corsair_tool,
    is_corsair_tool,
)

TOOL_STATUS_SUCCESS = "success"
TOOL_STATUS_ERROR = "error"


def tool_message(
    content: str,
    *,
    tool_call_id: str,
    name: str,
    status: str = TOOL_STATUS_SUCCESS,
    additional_kwargs: dict | None = None,
) -> ToolMessage:
    """Build the result message every engine returns to its model."""

    return ToolMessage(
        content=content,
        tool_call_id=tool_call_id,
        name=name,
        status=status,
        additional_kwargs=additional_kwargs or {},
    )


class ToolExecutor:
    """Run one tool call against the tools configured for a request."""

    def __init__(
        self,
        tools: Sequence[BaseTool],
        request: LLMRequest | None,
        user: User | None,
        messages: Sequence[BaseMessage] = (),
        selected_skills: Sequence | None = None,
        script_skill_names: Sequence[str] | None = None,
    ) -> None:
        self._tools = list(tools)
        self._request = request
        self._user = user
        self._messages = messages
        self._selected_skills = list(selected_skills or [])
        self._script_skill_names = list(script_skill_names or [])
        # IMPORTANT NOTE: bound Corsair tools keep their canonical dotted path in
        # metadata; the model only ever emits the sanitized (underscored) name.
        self._corsair_paths = {
            tool.name: (getattr(tool, "metadata", None) or {}).get("corsair_path")
            for tool in self._tools
        }
        self._corsair_paths = {
            name: path for name, path in self._corsair_paths.items() if path
        }

    @property
    def corsair_paths(self) -> dict[str, str]:
        """Map each bound Corsair tool's model-facing name to its dotted path."""

        return self._corsair_paths

    async def try_connector(
        self,
        tool_name: str,
        args: dict,
        *,
        tool_call_id: str,
    ) -> ToolMessage | None:
        """Run a connector-backed call, or return ``None`` for a LangChain tool.

        Connector tools are handled outside ``ToolNode`` so the request context
        (credentials, user token) reaches the implementation.
        """

        if is_corsair_tool(tool_name) and self._request is not None:
            return await self._corsair(tool_name, args, tool_call_id)
        if tool_name == "outlook_send_email" and self._request is not None:
            return await self._outlook(tool_name, args, tool_call_id)
        if is_queue_tool_name(tool_name) and self._request is not None and self._is_builtin_queue_tool(tool_name):
            return await self._queues(tool_name, args, tool_call_id)
        if split_m365_tool_name(tool_name) and self._request is not None and self._is_builtin_m365_tool(tool_name):
            return await self._m365(tool_name, args, tool_call_id)
        if tool_name == RUN_PYTHON_TOOL_NAME:
            return await self._run_python(args, tool_call_id)
        if tool_name == RUN_SKILL_SCRIPT_TOOL_NAME:
            return await self._run_skill_script(args, tool_call_id)
        if tool_name == SAVE_AUTOMATION_TOOL_NAME:
            return await self._save_automation(args, tool_call_id)
        return None

    async def execute(
        self,
        tool_name: str,
        args: dict,
        *,
        tool_call_id: str,
    ) -> ToolMessage:
        """Run one call: connector-routed tools first, then the LangChain tool."""

        connector_result = await self.try_connector(
            tool_name,
            args,
            tool_call_id=tool_call_id,
        )
        if connector_result is not None:
            return connector_result

        tool = next((item for item in self._tools if item.name == tool_name), None)
        if tool is None:
            return tool_message(
                f"Tool '{tool_name}' is not configured for this agent.",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )

        node = ToolNode([tool])
        result = await node.ainvoke(
            {
                "messages": [
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": tool_call_id or tool_name,
                                "name": tool_name,
                                "args": args,
                                "type": "tool_call",
                            }
                        ],
                    )
                ]
            },
            # IMPORTANT NOTE: ToolNode outside a compiled graph still reads its
            # runtime from this private config key; without it every call fails.
            config={"configurable": {"__pregel_runtime": Runtime()}},
        )
        for message in result.get("messages") or []:
            if isinstance(message, ToolMessage):
                return message
        return tool_message(
            "The tool returned no result.",
            tool_call_id=tool_call_id,
            name=tool_name,
            status=TOOL_STATUS_ERROR,
        )

    async def _run_python(self, args: dict, tool_call_id: str) -> ToolMessage:
        content, is_error = await run_python_call(
            self._request,
            self._user,
            args,
            attachments=attachments_in(self._messages),
            skill_files=skill_files_for_run_python(
                self._selected_skills, self._user, self._script_skill_names
            )
            if home_chat_sandbox_offered(self._request)
            else None,
        )
        return tool_message(
            content,
            tool_call_id=tool_call_id,
            name=RUN_PYTHON_TOOL_NAME,
            status=TOOL_STATUS_ERROR if is_error else TOOL_STATUS_SUCCESS,
        )

    async def _run_skill_script(self, args: dict, tool_call_id: str) -> ToolMessage:
        content, is_error = await run_skill_script_call(
            self._request,
            self._user,
            args,
            self._selected_skills,
            attachments=attachments_in(self._messages),
            script_skill_names=self._script_skill_names,
        )
        return tool_message(
            content,
            tool_call_id=tool_call_id,
            name=RUN_SKILL_SCRIPT_TOOL_NAME,
            status=TOOL_STATUS_ERROR if is_error else TOOL_STATUS_SUCCESS,
        )

    async def _save_automation(self, args: dict, tool_call_id: str) -> ToolMessage:
        content, is_error = await save_automation_call(self._request, self._user, args)
        return tool_message(
            content,
            tool_call_id=tool_call_id,
            name=SAVE_AUTOMATION_TOOL_NAME,
            status=TOOL_STATUS_ERROR if is_error else TOOL_STATUS_SUCCESS,
        )

    async def _corsair(
        self,
        tool_name: str,
        args: dict,
        tool_call_id: str,
    ) -> ToolMessage:
        if not isinstance(self._user, User):
            return tool_message(
                "User authentication context missing for Corsair tool.",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )

        try:
            result = await invoke_corsair_tool(
                tool_name=self._corsair_paths.get(tool_name, tool_name),
                arguments=args,
                llm_request=self._request,
                user=self._user,
            )
        except CorsairSidecarServiceError as exc:
            body = exc.response_body if isinstance(exc.response_body, dict) else {}
            if body.get("needsConnect") or body.get("errorType") == "auth_failed":
                logger.warning("Corsair connection needs reconnect for %s", tool_name)
                reconnectMessage = (
                    f"The {tool_name} connection expired, was revoked, or is invalid. Reconnect it to continue."
                    if getattr(self._request, "action", None) == "LandingChat"
                    else f"The {tool_name} connection expired or was revoked. Reconnect it to continue."
                )
                return tool_message(
                    reconnectMessage,
                    tool_call_id=tool_call_id,
                    name=tool_name,
                    status=TOOL_STATUS_ERROR,
                    additional_kwargs={
                        "worc_reconnect": {
                            "credential_id": exc.credential_id,
                            "scope": exc.credential_scope,
                        }
                    },
                )
            logger.exception("Corsair sidecar tool failed for %s", tool_name)
            return tool_message(
                f"Error invoking Corsair tool {tool_name}: {exc}",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )
        except Exception as exc:
            logger.exception("Corsair sidecar tool failed for %s", tool_name)
            return tool_message(
                f"Error invoking Corsair tool {tool_name}: {exc}",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )

        if result.get("success"):
            content = (
                json.dumps(result.get("data"))
                if result.get("data") is not None
                else "Corsair tool executed successfully."
            )
            if any(tool.name == RUN_PYTHON_TOOL_NAME for tool in self._tools):
                content = (
                    await save_connector_result(self._request, self._user, tool_name, content)
                    or content
                )
            return tool_message(
                content,
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_SUCCESS,
            )

        return tool_message(
            f"Corsair tool failed: {result.get('error') or result.get('message') or result}",
            tool_call_id=tool_call_id,
            name=tool_name,
            status=TOOL_STATUS_ERROR,
        )

    def _is_builtin_queue_tool(self, tool_name: str) -> bool:
        tool = next((item for item in self._tools if item.name == tool_name), None)
        return tool is not None and any(tool is builtin for builtin in QUEUE_TOOLS)

    def _is_builtin_m365_tool(self, tool_name: str) -> bool:
        tool = next((item for item in self._tools if item.name == tool_name), None)
        coroutine = getattr(tool, "coroutine", None)
        # IMPORTANT NOTE: a bound tool is a copy naming its addresses, so identity is
        # the built-in coroutine, which a same-named custom tool does not share.
        return coroutine is not None and any(coroutine is builtin.coroutine for builtin in M365_TOOLS)

    async def _m365(
        self,
        tool_name: str,
        args: dict,
        tool_call_id: str,
    ) -> ToolMessage:
        status = TOOL_STATUS_ERROR
        if not isinstance(self._user, User):
            content = "User authentication context missing for the Microsoft 365 tool."
        else:
            agent_id = str(
                getattr(self._request, "flow_version_id", None)
                or getattr(self._request, "ref_id", "")
                or ""
            )
            try:
                content = await execute_m365_tool_call(tool_name, args, self._user, agent_id)
                status = TOOL_STATUS_SUCCESS
            except M365ToolError as exc:
                content = str(exc)
            except Exception:
                logger.exception("Microsoft 365 tool failed for %s", tool_name)
                content = "The Microsoft 365 action failed. Tell the user it could not be completed."
        return tool_message(
            content,
            tool_call_id=tool_call_id,
            name=tool_name,
            status=status,
        )

    async def _queues(
        self,
        tool_name: str,
        args: dict,
        tool_call_id: str,
    ) -> ToolMessage:
        if not isinstance(self._user, User):
            return tool_message(
                "User authentication context missing for Queues tool.",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )
        if not self._is_builtin_queue_tool(tool_name):
            return tool_message(
                f"Tool '{tool_name}' is not configured for this agent.",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )

        action = tool_name.removeprefix(f"{QUEUES_TOOL_ROOT}_")
        try:
            require_queue_tool_action(
                self._request.tool_config if self._request is not None else None,
                action,
            )
            agent_id = str(
                getattr(self._request, "flow_version_id", None)
                or getattr(self._request, "ref_id", "")
                or ""
            )
            content = await execute_queue_tool_call(action, args, self._user, agent_id)
        except QueueToolError as exc:
            return tool_message(
                str(exc),
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )
        except Exception:
            logger.exception("Queues tool failed for %s", tool_name)
            return tool_message(
                "The queue action failed. Tell the user it could not be completed.",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )
        return tool_message(
            content,
            tool_call_id=tool_call_id,
            name=tool_name,
            status=TOOL_STATUS_SUCCESS,
        )

    async def _outlook(
        self,
        tool_name: str,
        args: dict,
        tool_call_id: str,
    ) -> ToolMessage:
        credential_name = _resolve_outlook_credential_name(self._request)
        if not credential_name:
            return tool_message(
                "No Outlook credential configured for this agent.",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )

        if not isinstance(self._user, User):
            return tool_message(
                "User authentication context missing.",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )

        # IMPORTANT NOTE: application-only M365 tokens cannot use Graph's /me
        # endpoint, so a sender mailbox must be supplied.
        from_address = args.get("from_address") or args.get("from") or self._user.email

        try:
            result = await send_email_via_outlook(
                user=self._user,
                credential_name=credential_name,
                to=args.get("to", ""),
                subject=args.get("subject", ""),
                body=args.get("body", ""),
                from_address=from_address,
                cc=args.get("cc"),
                bcc=args.get("bcc"),
                agent_id=getattr(self._request, "ref_id", None),
                agent_name=getattr(self._request, "ref_name", None),
            )
        except Exception as exc:
            logger.exception("Outlook send email tool failed")
            return tool_message(
                f"Error sending email via Outlook: {exc}",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_ERROR,
            )

        # IMPORTANT NOTE: WorkspaceAPIs wraps connector failures inside a 200 HTTP
        # response, so the real status code and error live in the nested payload.
        nested_status = _extract_connector_status(result)
        nested_error = _extract_connector_error(result)

        if result.get("status") == "success" and nested_status and 200 <= nested_status < 300:
            return tool_message(
                f"Email sent successfully via Outlook. Response: {result.get('response')}",
                tool_call_id=tool_call_id,
                name=tool_name,
                status=TOOL_STATUS_SUCCESS,
            )

        detail = nested_error or result.get("error") or result.get("message")
        return tool_message(
            f"Failed to send email via Outlook: {detail}",
            tool_call_id=tool_call_id,
            name=tool_name,
            status=TOOL_STATUS_ERROR,
        )


def _resolve_outlook_credential_name(request: LLMRequest | None) -> str | None:
    """Find the Outlook credential name from the request's tool_config."""

    for config in (request.tool_config if request is not None else None) or []:
        if isinstance(config, dict):
            if (config.get("tool") or "").lower() == "outlook":
                return config.get("credential_name")
        elif isinstance(config, ToolConfig):
            if config.tool.lower() == "outlook":
                return config.credential_name
    return None


def _extract_connector_status(result: dict) -> int | None:
    """Return the nested connector HTTP status code from a cloud-connector result.

    The WorkspaceAPIs cloud connector returns a 200-level HTTP envelope even
    when the underlying M365/Graph call fails. The real status lives at
    ``result.response.data.response.statusCode``. Returns ``None`` when absent.
    """
    try:
        envelope = (result or {}).get("response") or {}
        if isinstance(envelope, dict):
            data = envelope.get("data") or {}
            if isinstance(data, dict):
                resp = data.get("response") or {}
                if isinstance(resp, dict):
                    return resp.get("statusCode")
        return None
    except Exception:
        return None


def _extract_connector_error(result: dict) -> str | None:
    """Return the nested connector error detail from a cloud-connector result.

    The real failure message lives at ``result.response.data.response.error``.
    Returns ``None`` when absent.
    """
    try:
        envelope = (result or {}).get("response") or {}
        if isinstance(envelope, dict):
            data = envelope.get("data") or {}
            if isinstance(data, dict):
                resp = data.get("response") or {}
                if isinstance(resp, dict):
                    err = resp.get("error") or resp.get("message")
                    return str(err) if err else None
        return None
    except Exception:
        return None
