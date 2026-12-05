from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

load_dotenv(Path(__file__).resolve().parents[1] / ".mcp.env")

API_URL = os.getenv("CALENDAR_API_URL", "http://127.0.0.1:8000").rstrip("/")
allowed_hosts = [
    host.strip()
    for host in os.getenv(
        "MCP_ALLOWED_HOSTS",
        "localhost,localhost:*,127.0.0.1,127.0.0.1:*",
    ).split(",")
    if host.strip()
]
allowed_origins = [
    origin.strip()
    for origin in os.getenv("MCP_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
mcp = FastMCP(
    "Shared Calendar",
    transport_security=TransportSecuritySettings(
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    ),
)


def _api_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    token = os.getenv("CALENDAR_API_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "Calendar MCP is not authenticated. Sign in to the calendar app and "
            "set CALENDAR_API_TOKEN in backend/.mcp.env."
        )

    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        f"{API_URL}{path}",
        data=body,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            **({"Content-Type": "application/json"} if body is not None else {}),
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            error_body = json.loads(error.read())
        except (json.JSONDecodeError, UnicodeDecodeError):
            error_body = None
        detail = error_body.get("detail") if isinstance(error_body, dict) else None
        message = detail if isinstance(detail, str) else str(error.reason)
        raise RuntimeError(f"Calendar API returned HTTP {error.code}: {message}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Could not reach the calendar API at {API_URL}: {error.reason}") from error

    if not isinstance(result, dict):
        raise RuntimeError("Calendar API returned an unexpected response.")
    return result


def _parse_datetime(value: str, argument_name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{argument_name} must be a valid ISO 8601 datetime.") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{argument_name} must include a timezone offset.")
    return parsed


@mcp.tool()
def list_calendar_events(
    start_time: str | None = None,
    end_time: str | None = None,
) -> dict[str, Any]:
    """List events on the shared calendar, optionally narrowed to an ISO 8601 time range."""
    events = _api_request("GET", "/events")
    if start_time is None and end_time is None:
        return events

    start = _parse_datetime(start_time, "start_time") if start_time else None
    end = _parse_datetime(end_time, "end_time") if end_time else None
    if start and end and end <= start:
        raise ValueError("end_time must be after start_time.")

    filtered = []
    for event in events.get("events", []):
        event_start = _parse_datetime(event["start_time"], "event start_time")
        event_end = _parse_datetime(event["end_time"], "event end_time")
        if (start is None or event_end > start) and (end is None or event_start < end):
            filtered.append(event)
    return {"events": filtered, "count": len(filtered)}


@mcp.tool()
def check_calendar_conflicts(
    start_time: str,
    end_time: str,
    timezone: str,
    summary: str = "Calendar event",
    exclude_event_id: str | None = None,
) -> dict[str, Any]:
    """Check a proposed time before booking; returns conflicts and up to three alternatives."""
    query = (
        "?" + urllib.parse.urlencode({"exclude_event_id": exclude_event_id})
        if exclude_event_id
        else ""
    )
    return _api_request(
        "POST",
        f"/events/check-conflicts{query}",
        {
            "summary": summary,
            "description": "",
            "start_time": start_time,
            "end_time": end_time,
            "timezone": timezone,
        },
    )


@mcp.tool()
def create_calendar_event(
    summary: str,
    start_time: str,
    end_time: str,
    timezone: str,
    description: str = "",
    confirm_conflicts: bool = False,
) -> dict[str, Any]:
    """Create an event. On conflict, show alternatives and ask the user before retrying with confirm_conflicts=true."""
    force = "true" if confirm_conflicts else "false"
    return _api_request(
        "POST",
        f"/events?force={force}",
        {
            "summary": summary,
            "description": description,
            "start_time": start_time,
            "end_time": end_time,
            "timezone": timezone,
        },
    )


@mcp.tool()
def update_calendar_event(
    event_id: str,
    summary: str | None = None,
    description: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    timezone: str | None = None,
    confirm_conflicts: bool = False,
) -> dict[str, Any]:
    """Update an event. On conflict, show alternatives and ask the user before retrying with confirm_conflicts=true."""
    payload = {
        key: value
        for key, value in {
            "summary": summary,
            "description": description,
            "start_time": start_time,
            "end_time": end_time,
            "timezone": timezone,
        }.items()
        if value is not None
    }
    if not payload:
        raise ValueError("Provide at least one event field to update.")
    force = "true" if confirm_conflicts else "false"
    return _api_request(
        "PATCH",
        f"/events/{urllib.parse.quote(event_id, safe='')}?force={force}",
        payload,
    )


@mcp.tool()
def delete_calendar_event(event_id: str, confirm_delete: bool = False) -> dict[str, Any]:
    """Delete an event only after the user explicitly confirms; retry with confirm_delete=true."""
    if not confirm_delete:
        return {
            "deleted": False,
            "requires_confirmation": True,
            "message": "Ask the user to confirm deleting this event, then retry with confirm_delete=true.",
        }
    return _api_request(
        "DELETE",
        f"/events/{urllib.parse.quote(event_id, safe='')}",
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
