from datetime import UTC, datetime

from app.conflicts import find_alternative_slots, find_conflicts


def dt(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def event(event_id: str, start: str, end: str) -> dict:
    return {
        "id": event_id,
        "start": {"dateTime": start},
        "end": {"dateTime": end},
    }


def test_back_to_back_events_do_not_conflict() -> None:
    existing = [event("one", "2026-12-04T08:30:00Z", "2026-12-04T09:00:00Z")]

    assert find_conflicts(
        dt("2026-12-04T09:00:00+00:00"),
        dt("2026-12-04T10:00:00+00:00"),
        existing,
        "UTC",
    ) == []


def test_overlapping_event_is_detected_and_can_be_excluded() -> None:
    existing = [event("one", "2026-12-04T09:30:00Z", "2026-12-04T10:30:00Z")]

    conflicts = find_conflicts(
        dt("2026-12-04T10:00:00+00:00"),
        dt("2026-12-04T11:00:00+00:00"),
        existing,
        "UTC",
    )
    assert [item["id"] for item in conflicts] == ["one"]
    assert find_conflicts(
        dt("2026-12-04T10:00:00+00:00"),
        dt("2026-12-04T11:00:00+00:00"),
        existing,
        "UTC",
        exclude_event_id="one",
    ) == []


def test_alternative_slots_observe_working_hours_and_existing_events() -> None:
    existing = [event("busy", "2026-12-04T09:00:00Z", "2026-12-04T10:00:00Z")]

    slots = find_alternative_slots(
        dt("2026-12-04T09:30:00+00:00"),
        dt("2026-12-04T10:30:00+00:00"),
        existing,
        "UTC",
        limit=2,
        working_hours_start=9,
        working_hours_end=12,
        step_minutes=30,
    )

    assert len(slots) == 2
    assert slots[0]["start_time"] == "2026-12-04T10:00:00+00:00"
    assert slots[1]["start_time"] == "2026-12-04T10:30:00+00:00"
