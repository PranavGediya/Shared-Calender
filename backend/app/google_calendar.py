from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import Resource, build
from googleapiclient.errors import HttpError
from google_auth_oauthlib.flow import Flow
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from app.config import get_settings
from app.database import get_database
from app.security import decrypt_credentials, encrypt_credentials

SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/calendar.events",
]


def google_client_config() -> dict[str, Any]:
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(
            status_code=503,
            detail="Google OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.",
        )
    return {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }


def create_oauth_flow(state: str, code_verifier: str | None = None) -> Flow:
    settings = get_settings()
    return Flow.from_client_config(
        google_client_config(),
        scopes=SCOPES,
        state=state,
        redirect_uri=settings.google_redirect_uri,
        code_verifier=code_verifier,
        autogenerate_code_verifier=code_verifier is None,
    )


def get_calendar_id() -> str:
    calendar_id = get_settings().google_calendar_id
    if not calendar_id:
        raise HTTPException(
            status_code=503,
            detail="GOOGLE_CALENDAR_ID is not configured.",
        )
    return calendar_id


def calendar_service(email: str) -> Resource:
    database = get_database()
    try:
        user = database.users.find_one({"email": email})
    except PyMongoError as error:
        raise HTTPException(status_code=503, detail="MongoDB is unavailable.") from error

    if not user or not user.get("credentials_encrypted"):
        raise HTTPException(status_code=401, detail="Google account is not connected.")

    credential_data = decrypt_credentials(user["credentials_encrypted"])
    try:
        credentials = Credentials.from_authorized_user_info(credential_data, SCOPES)
    except (ValueError, KeyError) as error:
        raise HTTPException(
            status_code=401,
            detail="Stored Google credentials are invalid. Sign in again.",
        ) from error

    if not credentials.valid:
        if not credentials.expired or not credentials.refresh_token:
            raise HTTPException(
                status_code=401,
                detail="Google authorization expired. Sign in again.",
            )
        try:
            credentials.refresh(Request())
        except RefreshError as error:
            raise HTTPException(
                status_code=401,
                detail="Google authorization expired. Sign in again.",
            ) from error
        _save_refreshed_credentials(email, credentials)

    return build("calendar", "v3", credentials=credentials, cache_discovery=False)


def _save_refreshed_credentials(email: str, credentials: Credentials) -> None:
    database = get_database()
    try:
        database.users.update_one(
            {"email": email},
            {
                "$set": {
                    "credentials_encrypted": encrypt_credentials(credentials.to_json()),
                    "updated_at": datetime.now(UTC),
                }
            },
        )
    except PyMongoError as error:
        raise HTTPException(status_code=503, detail="MongoDB is unavailable.") from error


def save_user_credentials(
    email: str,
    name: str,
    credentials: Credentials,
) -> str:
    database = get_database()
    now = datetime.now(UTC)
    try:
        previous = database.users.find_one(
            {"email": email},
            {"credentials_encrypted": 1},
        )
        if (
            not credentials.refresh_token
            and previous
            and previous.get("credentials_encrypted")
        ):
            previous_data = decrypt_credentials(previous["credentials_encrypted"])
            credentials.refresh_token = previous_data.get("refresh_token")

        user = database.users.find_one_and_update(
            {"email": email},
            {
                "$set": {
                    "name": name,
                    "credentials_encrypted": encrypt_credentials(credentials.to_json()),
                    "updated_at": now,
                },
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
            projection={"_id": 1},
        )
    except PyMongoError as error:
        raise HTTPException(status_code=503, detail="MongoDB is unavailable.") from error
    if user is None:
        raise HTTPException(status_code=500, detail="MongoDB did not return the saved user.")
    return str(user["_id"])


def google_user_info(credentials: Credentials) -> dict[str, str]:
    try:
        service = build("oauth2", "v2", credentials=credentials, cache_discovery=False)
        result = service.userinfo().get().execute()
    except HttpError as error:
        raise HTTPException(
            status_code=502,
            detail="Google could not verify the authenticated account.",
        ) from error

    email = result.get("email")
    if not isinstance(email, str) or not email:
        raise HTTPException(status_code=401, detail="Google did not return an account email.")
    name = result.get("name")
    return {"email": email, "name": name if isinstance(name, str) and name else email}


def execute_google(request: Any) -> Any:
    try:
        return request.execute()
    except HttpError as error:
        google_status = int(error.resp.status)
        if google_status == 403:
            detail = (
                "Google denied access. Confirm the shared calendar is writable by this account "
                "and the required Calendar API scopes are enabled."
            )
        elif google_status == 404:
            detail = "The shared Google Calendar or event was not found."
        elif google_status == 401:
            detail = "Google authorization expired. Sign in again."
        else:
            detail = "Google Calendar API request failed."
        status_code = google_status if 400 <= google_status < 500 else 502
        raise HTTPException(status_code=status_code, detail=detail) from error


def list_google_events(
    service: Resource,
    time_min: datetime,
    time_max: datetime,
) -> list[dict[str, Any]]:
    calendar_id = get_calendar_id()
    events: list[dict[str, Any]] = []
    page_token: str | None = None

    while True:
        response = execute_google(
            service.events().list(
                calendarId=calendar_id,
                timeMin=time_min.astimezone(UTC).isoformat(),
                timeMax=time_max.astimezone(UTC).isoformat(),
                singleEvents=True,
                orderBy="startTime",
                maxResults=2500,
                pageToken=page_token,
            )
        )
        events.extend(response.get("items", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            return events


def identity_from_event(event: dict[str, Any]) -> tuple[str, str]:
    creator = event.get("creator") or {}
    organizer = event.get("organizer") or {}
    email = creator.get("email") or organizer.get("email") or "unknown"
    name = creator.get("displayName") or organizer.get("displayName") or email
    return email, name
