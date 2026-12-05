from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def get_timezone(timezone_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as error:
        raise ValueError(f"Unknown timezone: {timezone_name}") from error


def ensure_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Event start and end times must include a timezone offset.")
    return value


def event_interval(event: dict[str, Any], fallback_timezone: str) -> tuple[datetime, datetime]:
    def parse_part(part: dict[str, str]) -> datetime:
        if "dateTime" in part:
            value = datetime.fromisoformat(part["dateTime"].replace("Z", "+00:00"))
            if value.tzinfo is None or value.utcoffset() is None:
                part_zone = get_timezone(part.get("timeZone", fallback_timezone))
                value = value.replace(tzinfo=part_zone)
            return value.astimezone(UTC)
        if "date" in part:
            event_date = date.fromisoformat(part["date"])
            part_zone = get_timezone(part.get("timeZone", fallback_timezone))
            return datetime.combine(event_date, time.min, tzinfo=part_zone).astimezone(UTC)
        raise ValueError("Calendar event is missing a valid start or end.")

    return parse_part(event["start"]), parse_part(event["end"])


def find_conflicts(
    start: datetime,
    end: datetime,
    events: list[dict[str, Any]],
    timezone_name: str,
    exclude_event_id: str | None = None,
) -> list[dict[str, Any]]:
    start_utc = ensure_aware(start).astimezone(UTC)
    end_utc = ensure_aware(end).astimezone(UTC)
    conflicts: list[dict[str, Any]] = []

    for event in events:
        if event.get("id") == exclude_event_id or event.get("status") == "cancelled":
            continue
        event_start, event_end = event_interval(event, timezone_name)
        if start_utc < event_end and end_utc > event_start:
            conflicts.append(event)

    return conflicts


def find_alternative_slots(
    start: datetime,
    end: datetime,
    events: list[dict[str, Any]],
    timezone_name: str,
    *,
    limit: int = 3,
    working_hours_start: int = 9,
    working_hours_end: int = 18,
    step_minutes: int = 30,
) -> list[dict[str, str]]:
    zone = get_timezone(timezone_name)
    local_start = ensure_aware(start).astimezone(zone)
    duration = ensure_aware(end).astimezone(UTC) - ensure_aware(start).astimezone(UTC)
    day_start = datetime.combine(
        local_start.date(), time(hour=working_hours_start), tzinfo=zone
    )
    day_end = datetime.combine(
        local_start.date(), time(hour=working_hours_end), tzinfo=zone
    )
    intervals = [
        event_interval(event, timezone_name)
        for event in events
        if event.get("status") != "cancelled"
    ]
    slots: list[dict[str, str]] = []
    cursor = day_start

    while cursor + duration <= day_end and len(slots) < limit:
        candidate_start = cursor.astimezone(UTC)
        candidate_end = (cursor + duration).astimezone(UTC)
        overlaps = any(
            candidate_start < existing_end and candidate_end > existing_start
            for existing_start, existing_end in intervals
        )
        if not overlaps:
            slots.append(
                {
                    "start_time": cursor.isoformat(),
                    "end_time": (cursor + duration).isoformat(),
                    "timezone": timezone_name,
                }
            )
        cursor += timedelta(minutes=step_minutes)

    return slots
