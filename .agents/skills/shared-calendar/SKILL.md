---
name: shared-calendar
description: Schedule, edit, and cancel shared calendar events using the authenticated calendar MCP tools.
---

# Shared Calendar

Use the connected Shared Calendar MCP tools to manage events. The Gemini or Claude app handles
voice input and transcription; use the transcribed request as the user's instruction.

## Scheduling

- Interpret relative dates in the configured calendar timezone. Use `Asia/Kolkata` for requests
  stated in IST. If the timezone is unclear, ask before booking.
- Confirm missing details such as event duration or an ambiguous event match instead of guessing.
- Before creating an event, call `check_calendar_conflicts` with its exact start, end, timezone,
  and summary. If there is no conflict, call `create_calendar_event`.
- Before editing, call `list_calendar_events` to identify the intended event. If multiple events
  match, ask which one. Call `check_calendar_conflicts` for the proposed time and pass the event
  ID as `exclude_event_id`; if there is no conflict, call `update_calendar_event`.
- Use ISO 8601 datetimes with an explicit UTC offset for every time argument.

## Conflict handling

- Never retry a conflicting create or edit with `confirm_conflicts=true` unless the user
  explicitly chooses to keep the conflicting time.
- Clearly state which booking overlaps, including the booking user's name and the conflicting
  start/end times in the event timezone. Present the `alternative_slots` returned by the tool.
- Wait for the user's next message. If they choose an alternative, use that exact slot and call
  the create or update tool in that turn. Check the slot again before booking it.
- If no alternatives are returned, ask the user for another time.

## Cancellation

- Locate the event with `list_calendar_events`; ask which one if the request is ambiguous.
- A direct request to cancel or remove a specific event is the user's confirmation. Call
  `delete_calendar_event` with `confirm_delete=true`. If the user has not clearly requested
  deletion, ask first and wait for confirmation.

## Voice examples

- "Schedule a one-hour design sync tomorrow at 3 PM IST."
- "Move my architecture review to 4:30 PM today."
- "Cancel the design sync tomorrow at 3 PM."

Summarize the result after each successful operation. Do not claim an event was changed unless the
tool response confirms success.
