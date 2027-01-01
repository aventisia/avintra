"""LangGraph tool schemas for the built-in Queues tool."""

from __future__ import annotations

from typing import Any

from langchain_core.tools import tool


@tool
async def avintra_queues_get_queue(queue_name: str) -> dict:
    """Retrieve a queue's details, schema and statuses by name.

    Args:
        queue_name: Exact name of a queue this agent may use.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_queues_create_work_item(
    queue_name: str,
    work_item_data: dict[str, Any],
    description: str | None = None,
    file_urls: list[str] | None = None,
) -> dict:
    """Create a work item in one of the agent's queues.

    Args:
        queue_name: Exact name of the target queue.
        work_item_data: JSON object with the fields required by the queue schema.
        description: Optional description for the new work item.
        file_urls: Optional file URLs to attach to the work item.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_queues_get_work_items(
    queue_name: str,
    status: str | None = None,
    sort_by: str | None = None,
    filter_by: str | None = None,
    top: int = 10,
    skip: int = 0,
) -> dict:
    """List work items from one of the agent's queues with optional status, sort and filter.

    Args:
        queue_name: Exact name of the queue.
        status: Optional status filter (Pending, InProgress, Completed, Failed or a custom status).
        sort_by: Optional sort expressions like 'Priority ASC, CreatedOn DESC'.
        filter_by: Optional filter expressions separated by uppercase AND, like "Priority = High AND Amount >= 1000". OR is not supported.
        top: Maximum number of items to return (default 10).
        skip: Number of items to skip (default 0).
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_queues_get_next_work_item(
    queue_name: str,
    status: str | None = None,
    sort_by: str | None = None,
    filter_by: str | None = None,
) -> dict:
    """Claim the next pending work item from a selected FIFO queue and mark it in progress.

    Args:
        queue_name: Exact name of the queue.
        status: Optional status filter.
        sort_by: Optional sort expressions like 'Priority ASC'.
        filter_by: Optional filter expressions like "Priority = High".
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_queues_get_work_item_by_id(work_item_id: str) -> dict:
    """Retrieve one work item by its ID from one of the agent's queues.

    Args:
        work_item_id: Work item GUID.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_queues_update_work_item(
    work_item_id: str,
    status: str | None = None,
    description: str | None = None,
    work_item_data: dict[str, Any] | None = None,
    file_urls: list[str] | None = None,
) -> dict:
    """Update only the supplied details of a work item in one of the agent's queues.

    Args:
        work_item_id: Work item GUID.
        status: Optional new status.
        description: Optional new description; omit to leave it unchanged.
        work_item_data: Optional fields to merge into the work item data.
        file_urls: Optional replacement file URLs.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_queues_route_work_item(work_item_id: str, queue_name: str) -> dict:
    """Route a work item to another of the agent's queues.

    Args:
        work_item_id: Work item GUID from one of the agent's queues.
        queue_name: Exact name of the destination queue, which the agent must also be able to use.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_queues_delete_work_item(work_item_id: str) -> dict:
    """Delete a work item permanently from one of the agent's queues.

    Args:
        work_item_id: Work item GUID.
    """

    return {"status": "requires_backend_execution"}


QUEUE_TOOLS = [
    avintra_queues_get_queue,
    avintra_queues_create_work_item,
    avintra_queues_get_work_items,
    avintra_queues_get_next_work_item,
    avintra_queues_get_work_item_by_id,
    avintra_queues_update_work_item,
    avintra_queues_route_work_item,
    avintra_queues_delete_work_item,
]
