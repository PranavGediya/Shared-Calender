import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main
from app.chat import interpret_calendar_message
from app.schemas import ChatIntent

USER = {"email": "user@example.com", "name": "Calendar User"}


@pytest.fixture
def client():
    main.app.dependency_overrides[main.current_user] = lambda: USER
    yield TestClient(main.app, base_url="http://localhost")
    main.app.dependency_overrides.pop(main.current_user, None)


def test_gemini_chat_requires_server_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(HTTPException, match="Set GEMINI_API_KEY on the backend"):
        interpret_calendar_message(
            "Schedule a design sync tomorrow",
            None,
            "Asia/Kolkata",
            datetime.fromisoformat("2026-12-05T14:00:00+05:30"),
        )


def test_chat_conflict_returns_alternative_choices(client):
    intent = ChatIntent(
        action="create",
        summary="Design sync",
        start_time="2026-12-06T15:00:00+05:30",
        end_time="2026-12-06T16:00:00+05:30",
        timezone="Asia/Kolkata",
    )
    conflict = {
        "has_conflict": True,
        "conflicts": [
            {
                "conflicting_event_summary": "Architecture review",
                "conflicting_user_name": "User A",
                "conflicting_user_email": "a@example.com",
                "conflicting_start": "2026-12-06T09:30:00Z",
                "conflicting_end": "2026-12-06T10:30:00Z",
            }
        ],
        "alternative_slots": [
            {
                "start_time": "2026-12-06T16:00:00+05:30",
                "end_time": "2026-12-06T17:00:00+05:30",
                "timezone": "Asia/Kolkata",
            }
        ],
    }

    with (
        patch("app.main.get_settings", return_value=SimpleNamespace(default_timezone="Asia/Kolkata")),
        patch("app.main.interpret_calendar_message", return_value=intent),
        patch("app.main.create_event", return_value={"success": False, "conflict": conflict}),
    ):
        response = client.post("/chat", json={"message": "Schedule a design sync tomorrow at 3 PM"})

    assert response.status_code == 200
    result = response.json()
    assert "User A has \"Architecture review\"" in result["reply"]
    assert result["pending_action"]["phase"] == "choose_slot"
    assert len(result["pending_action"]["alternative_slots"]) == 1


def test_chat_books_only_the_selected_alternative(client):
    intent = ChatIntent(
        action="create",
        summary="Design sync",
        start_time="2026-12-06T15:00:00+05:30",
        end_time="2026-12-06T16:00:00+05:30",
        timezone="Asia/Kolkata",
    )
    pending = {
        "phase": "choose_slot",
        "intent": intent.model_dump(mode="json"),
        "alternative_slots": [
            {
                "start_time": "2026-12-06T16:00:00+05:30",
                "end_time": "2026-12-06T17:00:00+05:30",
                "timezone": "Asia/Kolkata",
            }
        ],
    }

    with patch("app.main.create_event", return_value={"success": True, "event": {"summary": "Design sync"}}) as create:
        response = client.post("/chat", json={"message": "1", "pending_action": pending})

    assert response.status_code == 200
    assert response.json()["refresh_calendar"] is True
    payload = create.call_args.args[0]
    assert payload.start_time.isoformat() == "2026-12-06T16:00:00+05:30"
    assert payload.end_time.isoformat() == "2026-12-06T17:00:00+05:30"


def test_chat_update_preserves_existing_event_duration(client):
    intent = ChatIntent(
        action="update",
        event_query="Architecture review",
        start_time="2026-12-06T16:30:00+05:30",
    )
    event = {
        "google_event_id": "event-2",
        "summary": "Architecture review",
        "start_time": "2026-12-06T09:00:00+05:30",
        "end_time": "2026-12-06T10:30:00+05:30",
        "timezone": "Asia/Kolkata",
    }

    with (
        patch("app.main.get_settings", return_value=SimpleNamespace(default_timezone="Asia/Kolkata")),
        patch("app.main.interpret_calendar_message", return_value=intent),
        patch("app.main.get_events", return_value={"events": [event]}),
        patch("app.main.update_event", return_value={"success": True, "event": {"summary": event["summary"]}}) as update,
    ):
        response = client.post(
            "/chat",
            json={"message": "Move my architecture review to 4:30 PM today"},
        )

    assert response.status_code == 200
    assert response.json()["refresh_calendar"] is True
    event_id, payload = update.call_args.args[:2]
    assert event_id == "event-2"
    assert payload.start_time.isoformat() == "2026-12-06T16:30:00+05:30"
    assert payload.end_time.isoformat() == "2026-12-06T18:00:00+05:30"


def test_chat_delete_requires_an_explicit_confirmation(client):
    intent = ChatIntent(action="delete", event_query="Design sync")
    event = {
        "google_event_id": "event-1",
        "summary": "Design sync",
        "start_time": "2026-12-06T09:30:00Z",
        "end_time": "2026-12-06T10:30:00Z",
        "timezone": "Asia/Kolkata",
    }

    with (
        patch("app.main.get_settings", return_value=SimpleNamespace(default_timezone="Asia/Kolkata")),
        patch("app.main.interpret_calendar_message", return_value=intent),
        patch("app.main.get_events", return_value={"events": [event]}),
        patch("app.main.delete_event") as delete,
    ):
        first_response = client.post("/chat", json={"message": "Cancel the design sync"})
        pending = first_response.json()["pending_action"]
        second_response = client.post(
            "/chat",
            json={"message": "yes", "pending_action": pending},
        )

    assert first_response.status_code == 200
    assert first_response.json()["pending_action"]["phase"] == "confirm_delete"
    assert second_response.status_code == 200
    assert second_response.json()["refresh_calendar"] is True
    delete.assert_called_once_with("event-1", user=USER)


def test_gemini_intent_request_keeps_api_key_out_of_url(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-api-key")
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=None)
    response.read.return_value = json.dumps(
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "action": "create",
                                        "summary": "Design sync",
                                        "event_query": None,
                                        "description": None,
                                        "start_time": "2026-12-06T15:00:00+05:30",
                                        "end_time": "2026-12-06T16:00:00+05:30",
                                        "timezone": "Asia/Kolkata",
                                        "clarification": None,
                                    }
                                )
                            }
                        ]
                    }
                }
            ]
        }
    ).encode()

    with patch("app.chat.urllib.request.urlopen", return_value=response) as urlopen:
        intent = interpret_calendar_message(
            "Schedule a design sync tomorrow at 3 PM",
            None,
            "Asia/Kolkata",
            datetime.fromisoformat("2026-12-05T14:00:00+05:30"),
        )

    request = urlopen.call_args.args[0]
    assert "test-api-key" not in request.full_url
    assert request.get_header("X-goog-api-key") == "test-api-key"
    assert intent.action == "create"
    assert intent.summary == "Design sync"
