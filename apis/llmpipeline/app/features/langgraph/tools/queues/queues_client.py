"""Execute built-in Queues tool calls against WorkspaceAPIs."""

from __future__ import annotations

import base64
import json
import re
import uuid
from typing import Any

import httpx

from app.core.config import settings, workspace_api_url
from app.features.auth.authenticated_user import User
from app.features.langgraph.tools.tool_config_utils import field

QUEUES_TOOL_ROOT = "queues"
TOOL_QUEUES_HEADER = "X-Queue-Tool-Queues"
TOOL_ACTIONS_HEADER = "X-Queue-Tool-Actions"

GET_QUEUE = "get_queue"
CREATE_WORK_ITEM = "create_work_item"
GET_WORK_ITEMS = "get_work_items"
GET_NEXT_WORK_ITEM = "get_next_work_item"
GET_WORK_ITEM_BY_ID = "get_work_item_by_id"
UPDATE_WORK_ITEM = "update_work_item"
ROUTE_WORK_ITEM = "route_work_item"
DELETE_WORK_ITEM = "delete_work_item"

QUEUE_TOOL_ACTIONS = frozenset(
    {
        GET_QUEUE,
        CREATE_WORK_ITEM,
        GET_WORK_ITEMS,
        GET_NEXT_WORK_ITEM,
        GET_WORK_ITEM_BY_ID,
        UPDATE_WORK_ITEM,
        ROUTE_WORK_ITEM,
        DELETE_WORK_ITEM,
    }
)

_OPERATOR_MAP = {
    "!=": "NotEqualTo",
    "=": "EqualTo",
    ">=": "GreaterThanOrEqual",
    "<=": "LessThanOrEqual",
    ">": "GreaterThan",
    "<": "LessThan",
    "contains": "Contains",
    "notcontains": "DoesNotContain",
    "startswith": "StartsWith",
    "endswith": "EndsWith",
    "dateafter": "DateAfter",
    "datebefore": "DateBefore",
    "dateonorafter": "DateOnOrAfter",
    "dateonorbefore": "DateOnOrBefore",
    "isnull": "IsNull",
    "isnotnull": "IsNotNull",
}


class QueueToolError(Exception):
    """A queue tool call that failed with a model-safe reason."""


def is_queue_tool_name(tool_name: str) -> bool:
    return any(tool_name == f"{QUEUES_TOOL_ROOT}_{action}" for action in QUEUE_TOOL_ACTIONS)


def resolve_queue_tool_queues(tool_config: list[Any] | None, action: str) -> list[str]:
    configured = False
    queues: list[str] = []
    seen: set[str] = set()
    for config in tool_config or []:
        root = str(field(config, "tool", "") or "").strip().lower()
        if root != QUEUES_TOOL_ROOT:
            continue
        actions = field(config, "actions", []) or []
        if not any(
            str(field(entry, "action", "") or "").strip() == action
            for entry in actions
        ):
            continue
        configured = True
        for queue in field(config, "queues", []) or []:
            name = str(queue or "").strip()
            if name and name.casefold() not in seen:
                seen.add(name.casefold())
                queues.append(name)
    if not configured:
        raise QueueToolError(
            f"The Queues action '{action}' is not configured for this agent."
        )
    if not queues:
        raise QueueToolError("No queues are selected for the Queues tool.")
    return queues


async def execute_queue_tool_call(
    action: str,
    args: dict[str, Any],
    user: User,
    queues: list[str],
) -> str:
    if action not in QUEUE_TOOL_ACTIONS:
        raise QueueToolError(f"Unknown Queues action '{action}'.")
    if not user.access_token:
        raise QueueToolError("User authentication context missing for Queues tool.")

    headers = {
        "Authorization": f"Bearer {user.access_token}",
        "X-Env-Type": user.env_type or "dev",
        TOOL_QUEUES_HEADER: _encode_header(queues),
        TOOL_ACTIONS_HEADER: _encode_header([action]),
    }
    if user.space_id:
        headers["X-Space-Id"] = user.space_id
    if user.queue_run_claim:
        headers["X-Queue-Run-Claim"] = user.queue_run_claim

    method, path, payload = await _build_request(action, args, user, queues)
    base_url = f"{workspace_api_url().rstrip('/')}/queue/tool"
    try:
        async with httpx.AsyncClient(
            base_url=base_url,
            timeout=httpx.Timeout(60.0),
            verify=settings.SSL_VERIFY,
        ) as client:
            response = await client.request(method, path, json=payload, headers=headers)
    except httpx.RequestError as exc:
        raise QueueToolError(f"Could not reach the queue service: {exc}") from exc

    if response.status_code >= 400:
        raise QueueToolError(_error_detail(response))

    return _format_result(action, _response_body(response))


def _encode_header(values: list[str]) -> str:
    return base64.b64encode(json.dumps(values).encode("utf-8")).decode("ascii")


async def _build_request(
    action: str,
    args: dict[str, Any],
    user: User,
    queues: list[str],
) -> tuple[str, str, dict[str, Any] | None]:
    if action == GET_QUEUE:
        queue_name = _require_selected_queue(args, queues)
        return "GET", f"/by-name/{_quote(queue_name)}", None

    if action == GET_WORK_ITEM_BY_ID:
        return "GET", f"/workitem/{_parse_guid(args, 'work_item_id')}", None

    if action == DELETE_WORK_ITEM:
        return "DELETE", f"/workitem/{_parse_guid(args, 'work_item_id')}", None

    if action == CREATE_WORK_ITEM:
        queue_name = _require_selected_queue(args, queues)
        payload: dict[str, Any] = {
            "queueName": queue_name,
            "workItemData": _work_item_data_text(args.get("work_item_data"), required=True),
        }
        if args.get("description") is not None:
            payload["description"] = str(args["description"])
        file_urls = _file_urls(args.get("file_urls"))
        if file_urls is not None:
            payload["fileUrls"] = file_urls
        return "POST", "/workitem", payload

    if action == GET_WORK_ITEMS:
        queue_name = _require_selected_queue(args, queues)
        payload = {
            "queueName": queue_name,
            "status": _optional_text(args.get("status")),
            "queuePriority": _parse_sort(args.get("sort_by")),
            "conditions": _parse_filter(args.get("filter_by")),
            "top": _optional_int(args.get("top"), default=10),
            "skip": _optional_int(args.get("skip"), default=0),
        }
        return "POST", "/workitem/list", payload

    if action == GET_NEXT_WORK_ITEM:
        queue_name = _require_selected_queue(args, queues)
        payload = {
            "queueName": queue_name,
            "status": _optional_text(args.get("status")),
            "queuePriority": _parse_sort(args.get("sort_by")),
            "conditions": _parse_filter(args.get("filter_by")),
        }
        return "PUT", "/workitem/next", payload

    if action == ROUTE_WORK_ITEM:
        work_item_id = _parse_guid(args, "work_item_id")
        queue_name = _require_selected_queue(args, queues)
        return "PUT", "/workitem/route", {
            "id": work_item_id,
            "queueName": queue_name,
        }

    if action == UPDATE_WORK_ITEM:
        work_item_id = _parse_guid(args, "work_item_id")
        existing = await _get_existing_work_item(work_item_id, user, queues)
        if existing is None:
            raise QueueToolError("Work item not found.")
        payload: dict[str, Any] = {"id": work_item_id}
        if existing.get("isUserModified") is not None:
            payload["isUserModified"] = bool(existing["isUserModified"])
        if args.get("status") is not None:
            payload["status"] = str(args["status"])
        if args.get("work_item_data") is not None:
            payload["workItemData"] = _work_item_data_text(
                args["work_item_data"], required=False
            )
        file_urls = _file_urls(args.get("file_urls"))
        if file_urls is not None:
            payload["fileUrls"] = file_urls
        if args.get("description") is not None:
            payload["description"] = str(args["description"])
        elif existing.get("description") is not None:
            payload["description"] = existing["description"]
        return "PUT", "/workitem", payload

    raise QueueToolError(f"Unknown Queues action '{action}'.")


async def _get_existing_work_item(
    work_item_id: str,
    user: User,
    queues: list[str],
) -> dict[str, Any] | None:
    # The backing update overwrites omitted description and user-modified flags, so read the current item first.
    headers = {
        "Authorization": f"Bearer {user.access_token}",
        "X-Env-Type": user.env_type or "dev",
        TOOL_QUEUES_HEADER: _encode_header(queues),
        TOOL_ACTIONS_HEADER: _encode_header([UPDATE_WORK_ITEM, GET_WORK_ITEM_BY_ID]),
    }
    if user.space_id:
        headers["X-Space-Id"] = user.space_id
    if user.queue_run_claim:
        headers["X-Queue-Run-Claim"] = user.queue_run_claim
    base_url = f"{workspace_api_url().rstrip('/')}/queue/tool"
    async with httpx.AsyncClient(
        base_url=base_url,
        timeout=httpx.Timeout(60.0),
        verify=settings.SSL_VERIFY,
    ) as client:
        response = await client.get(f"/workitem/{work_item_id}", headers=headers)
    if response.status_code >= 400:
        raise QueueToolError(_error_detail(response))
    data = (_response_body(response) or {}).get("data")
    return data if isinstance(data, dict) else None


def _require_selected_queue(args: dict[str, Any], queues: list[str]) -> str:
    name = str(args.get("queue_name") or "").strip()
    if not name:
        raise QueueToolError("A queue name is required.")
    if name.casefold() not in {queue.casefold() for queue in queues}:
        raise QueueToolError(
            f"Queue '{name}' is not one of the queues selected for this agent."
        )
    return name


def _parse_guid(args: dict[str, Any], key: str) -> str:
    raw = str(args.get(key) or "").strip()
    try:
        return str(uuid.UUID(raw))
    except (ValueError, AttributeError) as exc:
        raise QueueToolError(f"'{raw}' is not a valid work item ID.") from exc


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_int(value: Any, *, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise QueueToolError(f"'{value}' is not a valid whole number.") from exc


def _work_item_data_text(value: Any, *, required: bool) -> str:
    if value is None or (isinstance(value, dict) and not value):
        if required:
            raise QueueToolError("work_item_data is required.")
        return ""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise QueueToolError("work_item_data must be a valid JSON object.") from exc
    else:
        parsed = value
    if not isinstance(parsed, dict):
        raise QueueToolError("work_item_data must be a JSON object.")
    return json.dumps(parsed, separators=(",", ":"), ensure_ascii=False)


def _file_urls(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, list):
        return [str(part).strip() for part in value if str(part).strip()]
    raise QueueToolError("file_urls must be a list of URLs.")


def _parse_sort(sort_by: Any) -> list[dict[str, str]]:
    text = str(sort_by or "").strip()
    if not text:
        return []
    result: list[dict[str, str]] = []
    for expression in text.split(","):
        tokens = expression.strip().split()
        if not tokens:
            continue
        if len(tokens) > 2:
            raise QueueToolError(
                f"Invalid sort expression '{expression.strip()}'. Expected '<Field> [ASC|DESC]'."
            )
        order_by = "Descending"
        if len(tokens) == 2:
            direction = tokens[1].upper()
            if direction == "ASC":
                order_by = "Ascending"
            elif direction == "DESC":
                order_by = "Descending"
            else:
                raise QueueToolError(
                    f"Invalid sort direction '{tokens[1]}' for field '{tokens[0]}'."
                )
        result.append({"field": tokens[0], "orderBy": order_by})
    return result


_FILTER_SEPARATOR = re.compile(r"\s*(?:&&)\s*|\s+(?:AND|&)\s+")
_UNSUPPORTED_OR = re.compile(r"\|\||\||\s+OR\s+", re.IGNORECASE)


def _parse_filter(filter_by: Any) -> list[dict[str, Any]]:
    text = str(filter_by or "").strip()
    if not text:
        return []
    if _UNSUPPORTED_OR.search(text):
        raise QueueToolError(
            "OR filters are not supported. Use uppercase AND between conditions."
        )
    conditions: list[dict[str, Any]] = []
    expressions = [
        part.strip()
        for part in _FILTER_SEPARATOR.split(text)
        if part.strip()
    ]
    operators = sorted(_OPERATOR_MAP, key=len, reverse=True)
    for expression in expressions:
        matched = False
        lowered = expression.lower()
        for op in operators:
            index = lowered.find(op.lower())
            if index < 0:
                continue
            field_name = expression[:index].strip()
            value = expression[index + len(op) :].strip()
            comparison = _OPERATOR_MAP[op]
            if not field_name:
                raise QueueToolError(
                    f"Missing field name in filter expression '{expression}'."
                )
            if comparison not in {"IsNull", "IsNotNull"} and not value:
                raise QueueToolError(
                    f"Missing filter value in filter expression '{expression}'."
                )
            conditions.append(
                {
                    "field": field_name,
                    "comparisonOperator": comparison,
                    "value": None
                    if comparison in {"IsNull", "IsNotNull"}
                    else value,
                }
            )
            matched = True
            break
        if not matched:
            raise QueueToolError(
                f"Invalid filter expression '{expression}'. Expected '<Field> <Operator> <Value>'."
            )
    return conditions


def _quote(value: str) -> str:
    from urllib.parse import quote

    return quote(value, safe="")


def _response_body(response: httpx.Response) -> Any:
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        return response.text


def _error_detail(response: httpx.Response) -> str:
    body = _response_body(response)
    if isinstance(body, dict):
        detail = body.get("message") or body.get("detail") or body.get("error")
        if detail:
            return f"Queues action failed: {detail}"
    if isinstance(body, str) and body.strip():
        return f"Queues action failed: {body.strip()[:500]}"
    return f"Queues action failed with status {response.status_code}."


def _format_result(action: str, body: Any) -> str:
    data = body.get("data") if isinstance(body, dict) and "data" in body else body
    message = body.get("message") if isinstance(body, dict) else None
    if action in {ROUTE_WORK_ITEM, DELETE_WORK_ITEM}:
        if data is False:
            raise QueueToolError(message or "The work item action did not succeed.")
        return str(message or "Done.")
    if data is None:
        return str(message or "No result.")
    if isinstance(data, (dict, list)):
        return json.dumps(data, ensure_ascii=False)
    return str(data)
