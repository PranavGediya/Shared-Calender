import io
import json
import urllib.error
from unittest.mock import Mock, patch

import pytest

from app import mcp_server


def test_api_request_sends_bearer_token_and_json_payload():
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=None)
    response.read.return_value = b'{"success": true}'

    with (
        patch.dict(
            "os.environ",
            {
                "CALENDAR_API_TOKEN": "test-token",
            },
        ),
        patch("app.mcp_server.API_URL", "http://calendar.test"),
        patch("app.mcp_server.urllib.request.urlopen", return_value=response) as urlopen,
    ):
        result = mcp_server._api_request("POST", "/events", {"summary": "Planning"})

    request = urlopen.call_args.args[0]
    assert request.full_url == "http://calendar.test/events"
    assert request.get_header("Authorization") == "Bearer test-token"
    assert json.loads(request.data) == {"summary": "Planning"}
    assert result == {"success": True}


def test_api_request_reports_backend_detail():
    error = urllib.error.HTTPError(
        "http://calendar.test/events",
        401,
        "Unauthorized",
        {},
        io.BytesIO(b'{"detail":"Google authorization expired."}'),
    )
    with (
        patch.dict("os.environ", {"CALENDAR_API_TOKEN": "test-token"}),
        patch("app.mcp_server.urllib.request.urlopen", side_effect=error),
    ):
        with pytest.raises(RuntimeError, match="HTTP 401: Google authorization expired"):
            mcp_server._api_request("GET", "/events")


def test_api_request_requires_app_session_token():
    with (
        patch.dict("os.environ", {}, clear=True),
        pytest.raises(RuntimeError, match="Sign in to the calendar app"),
    ):
        mcp_server._api_request("GET", "/events")


def test_create_event_does_not_force_conflicts_by_default():
    with patch("app.mcp_server._api_request", return_value={"success": False}) as request:
        result = mcp_server.create_calendar_event(
            "Planning",
            "2026-12-07T10:00:00+05:30",
            "2026-12-07T11:00:00+05:30",
            "Asia/Kolkata",
        )

    assert result == {"success": False}
    assert request.call_args.args[:2] == ("POST", "/events?force=false")


def test_create_event_only_forces_conflict_after_confirmation():
    with patch("app.mcp_server._api_request", return_value={"success": True}) as request:
        mcp_server.create_calendar_event(
            "Planning",
            "2026-12-07T10:00:00+05:30",
            "2026-12-07T11:00:00+05:30",
            "Asia/Kolkata",
            confirm_conflicts=True,
        )

    assert request.call_args.args[:2] == ("POST", "/events?force=true")


def test_delete_requires_explicit_confirmation():
    with patch("app.mcp_server._api_request") as request:
        result = mcp_server.delete_calendar_event("event-id")

    assert result["deleted"] is False
    assert result["requires_confirmation"] is True
    request.assert_not_called()


def test_delete_calls_api_after_explicit_confirmation():
    with patch(
        "app.mcp_server._api_request",
        return_value={"success": True},
    ) as request:
        result = mcp_server.delete_calendar_event("event/id", confirm_delete=True)

    assert result == {"success": True}
    assert request.call_args.args == ("DELETE", "/events/event%2Fid")


def test_update_sends_only_provided_fields_without_forcing_conflicts():
    with patch(
        "app.mcp_server._api_request",
        return_value={"success": False, "conflict": {"has_conflict": True}},
    ) as request:
        mcp_server.update_calendar_event("event-id", summary="Planning")

    assert request.call_args.args == (
        "PATCH",
        "/events/event-id?force=false",
        {"summary": "Planning"},
    )


def test_list_events_filters_by_overlap_with_requested_range():
    events = [
        {
            "id": "inside",
            "start_time": "2026-12-07T10:00:00+00:00",
            "end_time": "2026-12-07T11:00:00+00:00",
        },
        {
            "id": "outside",
            "start_time": "2026-12-08T10:00:00+00:00",
            "end_time": "2026-12-08T11:00:00+00:00",
        },
    ]
    with patch(
        "app.mcp_server._api_request",
        return_value={"events": events, "count": len(events)},
    ):
        result = mcp_server.list_calendar_events(
            "2026-12-07T09:00:00+00:00",
            "2026-12-07T12:00:00+00:00",
        )

    assert result == {"events": [events[0]], "count": 1}
