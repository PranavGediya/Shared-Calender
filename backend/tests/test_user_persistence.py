from types import SimpleNamespace
from unittest.mock import Mock, patch

from bson import ObjectId
from fastapi.security import HTTPAuthorizationCredentials
from pymongo import ReturnDocument

from app.google_calendar import save_user_credentials
from app.main import current_user
from app.security import create_session_token


def test_saving_user_credentials_returns_mongodb_id():
    user_id = ObjectId("656f1f1f1f1f1f1f1f1f1f1f")
    users = Mock()
    users.find_one.return_value = None
    users.find_one_and_update.return_value = {"_id": user_id}
    database = SimpleNamespace(users=users)
    credentials = Mock()
    credentials.to_json.return_value = '{"refresh_token":"refresh"}'

    with (
        patch("app.google_calendar.get_database", return_value=database),
        patch("app.google_calendar.encrypt_credentials", return_value="encrypted"),
    ):
        saved_id = save_user_credentials("user@example.com", "Example User", credentials)

    assert saved_id == str(user_id)
    users.find_one_and_update.assert_called_once()
    args, kwargs = users.find_one_and_update.call_args
    assert args[0] == {"email": "user@example.com"}
    assert args[1]["$set"]["name"] == "Example User"
    assert args[1]["$set"]["credentials_encrypted"] == "encrypted"
    assert kwargs["upsert"] is True
    assert kwargs["return_document"] == ReturnDocument.AFTER


def test_authenticated_user_includes_mongodb_id():
    settings = SimpleNamespace(session_secret="s" * 32, session_ttl_hours=1)

    with patch("app.security.get_settings", return_value=settings):
        token = create_session_token("user@example.com", "Example User", "mongo-user-id")
        user = current_user(
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        )

    assert user == {
        "id": "mongo-user-id",
        "email": "user@example.com",
        "name": "Example User",
    }
