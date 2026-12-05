from __future__ import annotations

import hmac
import logging
import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.exceptions import GoogleAuthError
from oauthlib.oauth2.rfc6749.errors import OAuth2Error
from pymongo.errors import PyMongoError
from requests.exceptions import RequestException
from starlette.responses import Response

from app.config import get_settings
from app.chat import interpret_calendar_message
from app.conflicts import (
    ensure_aware,
    event_interval,
    find_alternative_slots,
    find_conflicts,
)
from app.database import get_database
from app.google_calendar import (
    calendar_service,
    create_oauth_flow,
    execute_google,
    get_calendar_id,
    google_user_info,
    identity_from_event,
    list_google_events,
    save_user_credentials,
)
from app.mcp_server import mcp as remote_mcp
from app.schemas import (
    CalendarChatRequest,
    CalendarChatResponse,
    ChatAlternativeSlot,
    ChatCandidate,
    ChatIntent,
    ChatPendingAction,
    EventCreate,
    EventUpdate,
    OAuthCodeExchange,
)
from app.security import (
    create_oauth_state,
    create_session_token,
    decode_session_token,
    verify_oauth_state,
)

logger = logging.getLogger("shared_calendar")
logging.basicConfig(level=logging.INFO)

mcp_http_app = remote_mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    async with remote_mcp.session_manager.run():
        yield


app = FastAPI(title="Shared Calendar API", version="1.0.0", lifespan=lifespan)
settings = get_settings()
mcp_allowed_origins = tuple(
    origin.strip()
    for origin in os.getenv("MCP_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
)
if "*" in mcp_allowed_origins:
    raise ValueError("MCP_ALLOWED_ORIGINS must contain exact origins and cannot use '*'.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[*settings.frontend_origins, *mcp_allowed_origins],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Last-Event-Id",
        "Mcp-Protocol-Version",
        "Mcp-Session-Id",
    ],
    expose_headers=["Mcp-Protocol-Version", "Mcp-Session-Id"],
)

bearer_scheme = HTTPBearer(auto_error=False)


@app.middleware("http")
async def protect_remote_mcp(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    if request.url.path.rstrip("/") == "/mcp" and request.method != "OPTIONS":
        expected_token = os.getenv("MCP_API_TOKEN", "").strip()
        if not expected_token:
            return JSONResponse(
                status_code=503,
                content={"detail": "MCP_API_TOKEN is not configured."},
            )
        if len(expected_token) < 32:
            return JSONResponse(
                status_code=503,
                content={"detail": "MCP_API_TOKEN must contain at least 32 characters."},
            )

        scheme, separator, supplied_token = request.headers.get(
            "authorization", ""
        ).partition(" ")
        if (
            scheme.lower() != "bearer"
            or not separator
            or not hmac.compare_digest(
                supplied_token.encode("utf-8"),
                expected_token.encode("utf-8"),
            )
        ):
            return JSONResponse(
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
                content={"detail": "A valid bearer token is required for the MCP endpoint."},
            )
    return await call_next(request)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, str]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Bearer token required.")
    payload = decode_session_token(credentials.credentials)
    user = {
        "email": payload["sub"],
        "name": payload.get("name", payload["sub"]),
    }
    if isinstance(payload.get("uid"), str) and payload["uid"]:
        user["id"] = payload["uid"]
    return user


def require_calendar_id() -> str:
    return get_calendar_id()


def _calendar_events_for_range(
    service: Any,
    start: datetime,
    end: datetime,
) -> list[dict[str, Any]]:
    return list_google_events(service, start, end)


def _metadata_by_event_id(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    ids = [event["id"] for event in events if event.get("id")]
    if not ids:
        return {}
    try:
        documents = get_database().event_metadata.find({"google_event_id": {"$in": ids}})
        return {doc["google_event_id"]: doc for doc in documents}
    except PyMongoError as error:
        raise HTTPException(status_code=503, detail="MongoDB is unavailable.") from error


def _event_response(
    event: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    metadata = metadata or {}
    timezone_name = (
        event.get("start", {}).get("timeZone")
        or event.get("end", {}).get("timeZone")
        or get_settings().default_timezone
    )
    start, end = event_interval(event, timezone_name)
    creator_email, creator_name = identity_from_event(event)

    def as_iso(value: datetime) -> str:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    return {
        "id": event["id"],
        "google_event_id": event["id"],
        "summary": event.get("summary", "(No title)"),
        "description": event.get("description", ""),
        "start_time": as_iso(start),
        "end_time": as_iso(end),
        "timezone": timezone_name,
        "creator_email": metadata.get("creator_email", creator_email),
        "creator_name": metadata.get("creator_name", creator_name),
        "created_at": metadata.get("created_at") or event.get("created"),
        "updated_at": metadata.get("updated_at") or event.get("updated"),
    }


def _conflict_response(
    conflicts: list[dict[str, Any]],
    metadata_by_id: dict[str, dict[str, Any]],
    alternatives: list[dict[str, str]],
    timezone_name: str,
) -> dict[str, Any]:
    conflict_items: list[dict[str, Any]] = []
    for event in conflicts:
        metadata = metadata_by_id.get(event.get("id", ""), {})
        event_data = _event_response(event, metadata)
        conflict_items.append(
            {
                "conflicting_event_id": event["id"],
                "conflicting_event_summary": event.get("summary", "(No title)"),
                "conflicting_user_email": event_data["creator_email"],
                "conflicting_user_name": event_data["creator_name"],
                "conflicting_start": event_data["start_time"],
                "conflicting_end": event_data["end_time"],
            }
        )

    names = ", ".join(sorted({item["conflicting_user_name"] for item in conflict_items}))
    message = (
        f"This time overlaps with {len(conflict_items)} event(s)"
        + (f" booked by {names}." if names else ".")
    )
    if not conflict_items:
        message = f"No scheduling conflict found ({timezone_name})."
    return {
        "has_conflict": bool(conflict_items),
        "message": message,
        "conflicts": conflict_items,
        "alternative_slots": alternatives,
    }


def _check_conflicts(
    service: Any,
    start: datetime,
    end: datetime,
    timezone_name: str,
    exclude_event_id: str | None = None,
) -> dict[str, Any]:
    start = ensure_aware(start)
    end = ensure_aware(end)
    events = _calendar_events_for_range(
        service,
        start - timedelta(days=1),
        end + timedelta(days=1),
    )
    conflicts = find_conflicts(
        start,
        end,
        events,
        timezone_name,
        exclude_event_id=exclude_event_id,
    )
    metadata = _metadata_by_event_id(conflicts)
    alternatives = (
        find_alternative_slots(
            start,
            end,
            events,
            timezone_name,
            limit=3,
            working_hours_start=settings.working_hours_start,
            working_hours_end=settings.working_hours_end,
            step_minutes=settings.slot_step_minutes,
        )
        if conflicts
        else []
    )
    return _conflict_response(conflicts, metadata, alternatives, timezone_name)


def _record_conflict(
    user_email: str,
    operation: str,
    response: dict[str, Any],
    event_id: str | None = None,
) -> None:
    if not response["has_conflict"]:
        return
    try:
        get_database().conflict_logs.insert_one(
            {
                "user_email": user_email,
                "operation": operation,
                "event_id": event_id,
                "conflicts": response["conflicts"],
                "recorded_at": datetime.now(UTC),
            }
        )
    except PyMongoError as error:
        raise HTTPException(status_code=503, detail="MongoDB is unavailable.") from error


def _event_body(
    summary: str,
    description: str,
    start: datetime,
    end: datetime,
    timezone_name: str,
) -> dict[str, Any]:
    return {
        "summary": summary,
        "description": description,
        "start": {
            "dateTime": ensure_aware(start).isoformat(),
            "timeZone": timezone_name,
        },
        "end": {
            "dateTime": ensure_aware(end).isoformat(),
            "timeZone": timezone_name,
        },
    }


def _store_event_metadata(
    event_id: str,
    user: dict[str, str],
    *,
    created: bool,
) -> None:
    now = datetime.now(UTC)
    update: dict[str, Any] = {
        "$set": {
            "updated_at": now,
            "last_modified_by": user["email"],
        }
    }
    if created:
        update["$set"].update(
            {
                "creator_email": user["email"],
                "creator_name": user["name"],
                "created_at": now,
            }
        )
    try:
        get_database().event_metadata.update_one(
            {"google_event_id": event_id},
            update,
            upsert=True,
        )
    except PyMongoError as error:
        raise HTTPException(status_code=503, detail="MongoDB is unavailable.") from error


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/auth/login")
def auth_login() -> dict[str, str]:
    state = create_oauth_state()
    flow = create_oauth_flow(state)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    if not flow.code_verifier:
        raise HTTPException(status_code=500, detail="OAuth PKCE verifier was not generated.")
    return {"auth_url": auth_url, "code_verifier": flow.code_verifier}


@app.get("/auth/callback", include_in_schema=False)
def auth_callback_redirect(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
) -> RedirectResponse:
    if error:
        params = {"error": error}
        if error_description:
            params["error_description"] = error_description
    elif code and state and verify_oauth_state(state):
        params = {"code": code, "state": state}
    else:
        raise HTTPException(status_code=400, detail="OAuth callback is invalid or expired.")

    frontend_home = settings.frontend_origins[0].rstrip("/") + "/"
    return RedirectResponse(
        url=f"{frontend_home}?{urlencode(params)}",
        status_code=302,
    )


@app.post("/auth/callback")
def auth_callback(payload: OAuthCodeExchange) -> dict[str, str]:
    if not verify_oauth_state(payload.state):
        raise HTTPException(status_code=400, detail="OAuth state is invalid or expired.")

    flow = create_oauth_flow(payload.state, payload.code_verifier)
    try:
        flow.fetch_token(code=payload.code)
    except OAuth2Error as error:
        oauth_error = getattr(error, "error", "")
        if oauth_error == "invalid_grant":
            detail = (
                "Google rejected the authorization code. Start a fresh sign-in; if it persists, "
                "verify the OAuth client secret and redirect URI."
            )
        elif oauth_error == "invalid_client":
            detail = (
                "Google rejected the OAuth client credentials. Verify GOOGLE_CLIENT_ID and "
                "GOOGLE_CLIENT_SECRET in backend/.env."
            )
        else:
            detail = "Google rejected the authorization code exchange."
        logger.warning("Google OAuth code exchange rejected (%s).", oauth_error or type(error).__name__)
        raise HTTPException(status_code=400, detail=detail) from error
    except GoogleAuthError as error:
        logger.warning("Google OAuth code exchange failed (%s).", type(error).__name__)
        raise HTTPException(status_code=400, detail="Google authorization code exchange failed.") from error
    except (RequestException, ValueError, OSError) as error:
        raise HTTPException(status_code=502, detail="Could not reach Google's OAuth service.") from error

    credentials = flow.credentials
    profile = google_user_info(credentials)
    user_id = save_user_credentials(profile["email"], profile["name"], credentials)
    return {
        "token": create_session_token(profile["email"], profile["name"], user_id),
        "token_type": "bearer",
    }


@app.get("/auth/me")
def auth_me(user: dict[str, str] = Depends(current_user)) -> dict[str, str]:
    return user


@app.get("/events")
def get_events(user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
    service = calendar_service(user["email"])
    now = datetime.now(UTC)
    events = _calendar_events_for_range(
        service,
        now - timedelta(days=90),
        now + timedelta(days=365),
    )
    metadata = _metadata_by_event_id(events)
    values = [_event_response(event, metadata.get(event["id"])) for event in events]
    return {"events": values, "count": len(values)}


@app.post("/events/check-conflicts")
def check_event_conflicts(
    payload: EventCreate,
    exclude_event_id: str | None = Query(default=None),
    user: dict[str, str] = Depends(current_user),
) -> dict[str, Any]:
    service = calendar_service(user["email"])
    return _check_conflicts(
        service,
        payload.start_time,
        payload.end_time,
        payload.timezone,
        exclude_event_id=exclude_event_id,
    )


@app.post("/events")
def create_event(
    payload: EventCreate,
    force: bool = Query(default=False),
    user: dict[str, str] = Depends(current_user),
) -> dict[str, Any]:
    service = calendar_service(user["email"])
    calendar_id = require_calendar_id()
    conflicts = _check_conflicts(
        service,
        payload.start_time,
        payload.end_time,
        payload.timezone,
    )
    _record_conflict(user["email"], "create", conflicts)
    if conflicts["has_conflict"] and not force:
        return {"success": False, "conflict": conflicts}

    event = execute_google(
        service.events().insert(
            calendarId=calendar_id,
            body=_event_body(
                payload.summary,
                payload.description,
                payload.start_time,
                payload.end_time,
                payload.timezone,
            ),
        )
    )
    _store_event_metadata(event["id"], user, created=True)
    metadata = _metadata_by_event_id([event]).get(event["id"])
    return {"success": True, "event": _event_response(event, metadata)}


@app.patch("/events/{event_id}")
def update_event(
    event_id: str,
    payload: EventUpdate,
    force: bool = Query(default=False),
    user: dict[str, str] = Depends(current_user),
) -> dict[str, Any]:
    service = calendar_service(user["email"])
    calendar_id = require_calendar_id()
    current = execute_google(
        service.events().get(calendarId=calendar_id, eventId=event_id)
    )
    patch = payload.model_dump(exclude_unset=True)
    current_start, current_end = event_interval(
        current,
        current.get("start", {}).get("timeZone")
        or get_settings().default_timezone,
    )
    summary = patch.get("summary", current.get("summary", "(No title)"))
    description = patch.get("description", current.get("description", ""))
    start = patch.get("start_time", current_start)
    end = patch.get("end_time", current_end)
    timezone_name = (
        patch.get("timezone")
        or current.get("start", {}).get("timeZone")
        or get_settings().default_timezone
    )
    if end <= start:
        raise HTTPException(status_code=422, detail="end_time must be after start_time.")

    conflicts = _check_conflicts(
        service,
        start,
        end,
        timezone_name,
        exclude_event_id=event_id,
    )
    _record_conflict(user["email"], "update", conflicts, event_id)
    if conflicts["has_conflict"] and not force:
        return {"success": False, "conflict": conflicts}

    updated = execute_google(
        service.events().patch(
            calendarId=calendar_id,
            eventId=event_id,
            body=_event_body(summary, description, start, end, timezone_name),
        )
    )
    _store_event_metadata(event_id, user, created=False)
    metadata = _metadata_by_event_id([updated]).get(event_id)
    return {"success": True, "event": _event_response(updated, metadata)}


@app.delete("/events/{event_id}")
def delete_event(
    event_id: str,
    user: dict[str, str] = Depends(current_user),
) -> dict[str, bool]:
    service = calendar_service(user["email"])
    calendar_id = require_calendar_id()
    execute_google(
        service.events().delete(calendarId=calendar_id, eventId=event_id)
    )
    try:
        get_database().event_metadata.delete_one({"google_event_id": event_id})
    except PyMongoError as error:
        raise HTTPException(status_code=503, detail="MongoDB is unavailable.") from error
    return {"success": True}


def _chat_time_label(value: datetime | str, timezone_name: str) -> str:
    parsed = (
        value
        if isinstance(value, datetime)
        else datetime.fromisoformat(value.replace("Z", "+00:00"))
    )
    local = parsed.astimezone(ZoneInfo(timezone_name))
    return (
        f"{local:%a} {local:%b} {local.day}, "
        f"{local.strftime('%I:%M %p').lstrip('0')} {timezone_name}"
    )


def _chat_clarification(
    intent: ChatIntent,
    question: str,
) -> CalendarChatResponse:
    return CalendarChatResponse(
        reply=question,
        pending_action=ChatPendingAction(
            phase="clarify",
            intent=intent,
            question=question,
        ),
    )


def _merge_chat_intents(previous: ChatIntent, current: ChatIntent) -> ChatIntent:
    if previous.action != current.action:
        return current
    merged = current.model_dump()
    previous_values = previous.model_dump()
    for field in ("summary", "event_query", "description", "start_time", "end_time", "timezone"):
        if merged[field] is None:
            merged[field] = previous_values[field]
    return ChatIntent(**merged)


def _chat_candidates(events: list[dict[str, Any]]) -> list[ChatCandidate]:
    candidates: list[ChatCandidate] = []
    for event in events[:5]:
        candidates.append(
            ChatCandidate(
                event_id=event["google_event_id"],
                summary=event["summary"],
                start_time=event["start_time"],
                end_time=event["end_time"],
                timezone=event["timezone"],
            )
        )
    return candidates


def _select_number(message: str, count: int) -> int | None:
    match = re.fullmatch(
        r"\s*(?:(?:book|choose|select|use)\s+)?(?:the\s+)?"
        r"(?:(?:alternative|option|event|slot)\s*)?"
        r"(\d+|first|second|third|fourth|fifth)"
        r"(?:\s+(?:one|slot|option|alternative))?\s*[.!]?\s*",
        message.casefold(),
    )
    if not match:
        return None
    number = {
        "first": 1,
        "second": 2,
        "third": 3,
        "fourth": 4,
        "fifth": 5,
    }.get(match.group(1), None)
    if number is None:
        try:
            number = int(match.group(1))
        except ValueError:
            return None
    return number - 1 if 1 <= number <= count else None


def _apply_chat_change(
    intent: ChatIntent,
    user: dict[str, str],
    *,
    event_id: str | None = None,
    alternative: ChatAlternativeSlot | None = None,
) -> CalendarChatResponse:
    event: dict[str, Any] | None = None
    if intent.action == "update":
        events = get_events(user)["events"]
        event = next(
            (item for item in events if item["google_event_id"] == event_id),
            None,
        )
        if event is None:
            raise HTTPException(status_code=404, detail="That calendar event no longer exists.")

    if alternative is not None:
        start_time = alternative.start_time
        end_time = alternative.end_time
        timezone_name = alternative.timezone
    elif intent.action == "create":
        start_time = intent.start_time
        end_time = intent.end_time
        timezone_name = intent.timezone or get_settings().default_timezone
        if start_time is not None and end_time is None:
            end_time = start_time + timedelta(hours=1)
    else:
        start_time = intent.start_time
        end_time = intent.end_time
        timezone_name = intent.timezone or event["timezone"]
        if start_time is not None and end_time is None:
            existing_start = datetime.fromisoformat(
                event["start_time"].replace("Z", "+00:00")
            )
            existing_end = datetime.fromisoformat(
                event["end_time"].replace("Z", "+00:00")
            )
            end_time = start_time + (existing_end - existing_start)

    if intent.action == "create":
        if start_time is None or intent.summary is None:
            raise HTTPException(status_code=422, detail="Event title and start time are required.")
        result = create_event(
            EventCreate(
                summary=intent.summary,
                description=intent.description or "",
                start_time=start_time,
                end_time=end_time,
                timezone=timezone_name,
            ),
            user=user,
        )
    else:
        if event_id is None:
            raise HTTPException(status_code=422, detail="Choose an event to update.")
        patch: dict[str, Any] = {}
        if intent.summary is not None:
            patch["summary"] = intent.summary
        if intent.description is not None:
            patch["description"] = intent.description
        if start_time is not None:
            patch["start_time"] = start_time
        if end_time is not None:
            patch["end_time"] = end_time
        if start_time is not None or end_time is not None or intent.timezone is not None:
            patch["timezone"] = timezone_name
        result = update_event(event_id, EventUpdate(**patch), user=user)

    if result.get("success"):
        event_summary = result.get("event", {}).get("summary", intent.summary or "Event")
        action_word = "Scheduled" if intent.action == "create" else "Updated"
        return CalendarChatResponse(
            reply=f"{action_word} \"{event_summary}\" on the shared calendar.",
            refresh_calendar=True,
        )

    conflict = result.get("conflict")
    if not isinstance(conflict, dict) or not conflict.get("has_conflict"):
        raise HTTPException(status_code=502, detail="The calendar returned an unexpected response.")

    conflict_lines = []
    for item in conflict.get("conflicts", []):
        creator = item.get("conflicting_user_name") or item.get("conflicting_user_email") or "another user"
        summary = item.get("conflicting_event_summary") or "another event"
        start_label = _chat_time_label(item["conflicting_start"], timezone_name)
        end_label = _chat_time_label(item["conflicting_end"], timezone_name)
        conflict_lines.append(
            f"{creator} has \"{summary}\" from {start_label} to {end_label}."
        )
    alternatives = [
        ChatAlternativeSlot.model_validate(slot)
        for slot in conflict.get("alternative_slots", [])
    ]
    reply = "That time conflicts with the shared calendar."
    if conflict_lines:
        reply += " " + " ".join(conflict_lines)
    if alternatives:
        labels = [
            f"{index + 1}) {_chat_time_label(slot.start_time, slot.timezone)}"
            for index, slot in enumerate(alternatives)
        ]
        reply += " Available alternatives: " + "; ".join(labels) + ". Choose one to book it."
    else:
        reply += " No alternative slots were found in the configured working hours."

    return CalendarChatResponse(
        reply=reply,
        pending_action=ChatPendingAction(
            phase="choose_slot",
            intent=intent,
            target_event_id=event_id,
            alternative_slots=alternatives,
        )
        if alternatives
        else None,
    )


def _handle_chat_intent(
    intent: ChatIntent,
    user: dict[str, str],
) -> CalendarChatResponse:
    if intent.action == "clarify":
        return CalendarChatResponse(
            reply=intent.clarification or "I can help schedule, edit, or cancel a calendar event."
        )
    if intent.action == "create":
        missing = []
        if not intent.summary:
            missing.append("the event title")
        if intent.start_time is None:
            missing.append("the date and start time")
        if missing:
            return _chat_clarification(
                intent,
                f"What is {' and '.join(missing)}?",
            )
        return _apply_chat_change(intent, user)

    if not intent.event_query:
        return _chat_clarification(intent, "Which existing event do you mean?")
    if intent.action == "update" and all(
        value is None
        for value in (
            intent.summary,
            intent.description,
            intent.start_time,
            intent.end_time,
            intent.timezone,
        )
    ):
        return _chat_clarification(intent, "What would you like to change about that event?")

    events = get_events(user)["events"]
    query = intent.event_query.casefold()
    matches = [
        event
        for event in events
        if query in event["summary"].casefold()
    ]
    if not matches:
        return CalendarChatResponse(
            reply=f'I could not find an event matching "{intent.event_query}". Try its calendar title.'
        )
    if len(matches) > 1:
        candidates = _chat_candidates(matches)
        options = [
            f"{index + 1}) {event.summary} — {_chat_time_label(event.start_time, event.timezone)}"
            for index, event in enumerate(candidates)
        ]
        return CalendarChatResponse(
            reply="I found multiple matching events. Which one do you mean? " + "; ".join(options),
            pending_action=ChatPendingAction(
                phase="choose_event",
                intent=intent,
                candidates=candidates,
            ),
        )

    event = matches[0]
    if intent.action == "delete":
        return CalendarChatResponse(
            reply=f'Do you want me to delete "{event["summary"]}"? Please confirm or say no.',
            pending_action=ChatPendingAction(
                phase="confirm_delete",
                intent=intent,
                target_event_id=event["google_event_id"],
                target_event_summary=event["summary"],
            ),
        )
    return _apply_chat_change(intent, user, event_id=event["google_event_id"])


@app.post("/chat", response_model=CalendarChatResponse)
def calendar_chat(
    payload: CalendarChatRequest,
    user: dict[str, str] = Depends(current_user),
) -> CalendarChatResponse:
    pending = payload.pending_action
    answer = payload.message.strip().casefold().rstrip(".!")
    if pending is not None and pending.phase != "confirm_delete" and answer in {
        "cancel",
        "never mind",
        "nevermind",
        "start over",
    }:
        return CalendarChatResponse(reply="Okay, I canceled that request.")

    if pending is not None and pending.phase == "confirm_delete":
        if answer in {"no", "no thanks", "keep it", "don't delete", "do not delete", "cancel"}:
            return CalendarChatResponse(reply="Okay, I left the event unchanged.")
        if answer not in {
            "yes",
            "confirm",
            "confirm delete",
            "delete it",
            "yes delete",
            "yes, delete it",
            "go ahead",
        }:
            return CalendarChatResponse(
                reply=f'Please confirm whether to delete "{pending.target_event_summary}".',
                pending_action=pending,
            )
        delete_event(pending.target_event_id or "", user=user)
        return CalendarChatResponse(
            reply=f'Deleted "{pending.target_event_summary}" from the shared calendar.',
            refresh_calendar=True,
        )

    if pending is not None and pending.phase == "choose_event":
        selected = _select_number(payload.message, len(pending.candidates))
        if selected is None:
            return CalendarChatResponse(
                reply="Reply with the number of the event you mean.",
                pending_action=pending,
            )
        candidate = pending.candidates[selected]
        if pending.intent.action == "delete":
            return CalendarChatResponse(
                reply=f'Do you want me to delete "{candidate.summary}"? Please confirm or say no.',
                pending_action=ChatPendingAction(
                    phase="confirm_delete",
                    intent=pending.intent,
                    target_event_id=candidate.event_id,
                    target_event_summary=candidate.summary,
                ),
            )
        return _apply_chat_change(
            pending.intent,
            user,
            event_id=candidate.event_id,
        )

    if pending is not None and pending.phase == "choose_slot":
        selected = _select_number(payload.message, len(pending.alternative_slots))
        if selected is None:
            return CalendarChatResponse(
                reply="Reply with the number of the alternative time you want to book.",
                pending_action=pending,
            )
        return _apply_chat_change(
            pending.intent,
            user,
            event_id=pending.target_event_id,
            alternative=pending.alternative_slots[selected],
        )

    settings = get_settings()
    intent = interpret_calendar_message(
        payload.message,
        pending,
        settings.default_timezone,
        datetime.now(UTC),
    )
    if pending is not None and pending.phase == "clarify":
        if intent.action == "clarify":
            return _chat_clarification(
                pending.intent,
                intent.clarification or pending.question or "Could you clarify the event details?",
            )
        intent = _merge_chat_intents(pending.intent, intent)
    return _handle_chat_intent(intent, user)


app.mount("/", mcp_http_app)
