from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ChatIntent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["create", "update", "delete", "clarify"]
    summary: str | None = Field(default=None, max_length=500)
    event_query: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=8000)
    start_time: datetime | None = None
    end_time: datetime | None = None
    timezone: str | None = Field(default=None, max_length=100)
    clarification: str | None = Field(default=None, max_length=1000)

    @field_validator("start_time", "end_time")
    @classmethod
    def require_timezone_offset(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Datetime values must include a timezone offset.")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except ZoneInfoNotFoundError as error:
                raise ValueError("timezone must be a valid IANA timezone.") from error
        return value

    @model_validator(mode="after")
    def require_positive_duration(self) -> ChatIntent:
        if (
            self.start_time is not None
            and self.end_time is not None
            and self.end_time <= self.start_time
        ):
            raise ValueError("end_time must be after start_time.")
        return self


class ChatAlternativeSlot(BaseModel):
    start_time: datetime
    end_time: datetime
    timezone: str

    @field_validator("start_time", "end_time")
    @classmethod
    def require_timezone_offset(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a timezone offset.")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timezone must be a valid IANA timezone.") from error
        return value


class ChatCandidate(BaseModel):
    event_id: str
    summary: str
    start_time: datetime
    end_time: datetime
    timezone: str


class ChatPendingAction(BaseModel):
    phase: Literal["clarify", "choose_event", "confirm_delete", "choose_slot"]
    intent: ChatIntent
    question: str | None = None
    target_event_id: str | None = None
    target_event_summary: str | None = None
    candidates: list[ChatCandidate] = Field(default_factory=list)
    alternative_slots: list[ChatAlternativeSlot] = Field(default_factory=list)


class CalendarChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    pending_action: ChatPendingAction | None = None


class CalendarChatResponse(BaseModel):
    reply: str
    pending_action: ChatPendingAction | None = None
    refresh_calendar: bool = False


class EventCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    summary: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=8000)
    start_time: datetime
    end_time: datetime
    timezone: str = Field(min_length=1, max_length=100)

    @field_validator("start_time", "end_time")
    @classmethod
    def require_timezone_offset(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a timezone offset.")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timezone must be a valid IANA timezone.") from error
        return value

    @model_validator(mode="after")
    def require_positive_duration(self) -> EventCreate:
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time.")
        return self


class EventUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    summary: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=8000)
    start_time: datetime | None = None
    end_time: datetime | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("start_time", "end_time")
    @classmethod
    def require_timezone_offset(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Datetime values must include a timezone offset.")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except ZoneInfoNotFoundError as error:
                raise ValueError("timezone must be a valid IANA timezone.") from error
        return value


class OAuthCodeExchange(BaseModel):
    code: str = Field(min_length=1)
    state: str = Field(min_length=1)
    code_verifier: str = Field(
        min_length=43,
        max_length=128,
        pattern=r"^[A-Za-z0-9._~-]{43,128}$",
    )
